"""Executes concept value plans as DuckDB SQL.

The SQL is a mechanical translation of a `ValuePlan`: it reads the plan's sources in order, keeps each person's or
household's first record, and classifies the raw value with that source's missing codes and code map and the plan's
range. It chooses no sources and decides nothing about what is missing.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import duckdb

from explorer.modules.concepts import ConceptValue, Entity, Kind, MissingReason, Source, SurveyModule, ValuePlan

type Parameter = int | float | str | list[int]

# The table holding each module's records, one row per person or household and wave, where it is not the module's own
# name: the link file is stored wide (`w1_ind_outcome` ...) in `link` and long, with a `wave` column, in
# `link_person_wave`.
TABLES = {SurveyModule.LINK: 'link_person_wave'}


@dataclass(frozen=True)
class Relation:
    """SQL selecting `id, wave, value, state, missing_reason, source, record` for a plan, with named parameters.

    `source` indexes the plan's sources; `record` is the winning record's row number in its source table, so ordering
    by it follows the order in which the source stores its records.
    """

    sql: str
    parameters: Mapping[str, Parameter]


def relation(plan: ValuePlan, persons: frozenset[int] | None, prefix: str = '') -> Relation:
    """The concept relation for a collected plan; `persons` as in `ConceptValues.values`.

    Parameter names start with `prefix`, so relations for several plans can be combined in one statement.
    """
    if plan.derivation is not None:
        from explorer.persistence.duckdb.concepts.derived import (
            relation as derived_relation,  # derived reads this module
        )

        return derived_relation(plan, persons, prefix)
    if plan.relation is not None:
        from explorer.persistence.duckdb.concepts.relational import (
            relation as relational_relation,  # relational reads this module
        )

        return relational_relation(plan, persons, prefix)
    if not plan.sources:
        raise ValueError(f'{plan.concept} is not collected in wave {plan.wave}')
    key = 'pid' if plan.entity is Entity.PERSON else 'hhid'
    parameters: dict[str, Parameter] = {f'{prefix}wave': plan.wave}
    if plan.minimum is not None:
        parameters[f'{prefix}minimum'] = plan.minimum
    if plan.maximum is not None:
        parameters[f'{prefix}maximum'] = plan.maximum
    scope = ''
    if persons is not None:
        parameters[f'{prefix}persons'] = sorted(persons)
        members = f'SELECT unnest(${prefix}persons::BIGINT[])'
        scope = (
            f' AND pid IN ({members})'
            if plan.entity is Entity.PERSON
            else f' AND hhid IN (SELECT hhid FROM person_wave WHERE wave = ${prefix}wave AND pid IN ({members}))'
        )
    tables: list[str] = []
    for index, source in enumerate(plan.sources):
        reason, state = _classify(plan, index, source, parameters, prefix)
        earlier = ''.join(
            f' AND NOT EXISTS (SELECT 1 FROM s{prior} WHERE s{prior}.id = r.id)' for prior in range(index)
        )
        # A skip_null source's NULL records count as absent, so the next source is tried (§4.3).
        present = f' AND {_quote(source.column)} IS NOT NULL' if source.skip_null else ''
        tables.append(
            f's{index} AS (SELECT id, value, {index} AS source, record, {reason} AS missing_reason, {state} AS state '
            f'FROM (SELECT {key} AS id, CAST({_quote(source.column)} AS DOUBLE) AS value, rowid AS record '
            f'FROM {_quote(TABLES.get(source.module, source.module))} WHERE wave = ${prefix}wave{scope}{present}) r '
            f'WHERE TRUE{earlier})'
        )
    union = ' UNION ALL '.join(f'SELECT * FROM s{index}' for index in range(len(plan.sources)))
    sql = (
        f'WITH {", ".join(tables)} SELECT id, ${prefix}wave AS wave, value, '
        'CASE WHEN missing_reason IS NULL THEN state END AS state, missing_reason, source, record '
        f'FROM ({union})'
    )
    return Relation(sql, parameters)


class DuckDbConceptValues:
    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection

    def values(self, plan: ValuePlan, persons: frozenset[int] | None) -> tuple[ConceptValue, ...]:
        if not plan.collected:
            return ()
        compiled = relation(plan, persons)
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                f'SELECT id, value, state, missing_reason, source FROM ({compiled.sql}) ORDER BY id',
                dict(compiled.parameters),
            ).fetchall()
        return tuple(concept_value(plan, row) for row in rows)


def concept_value(plan: ValuePlan, row: Sequence[object]) -> ConceptValue:
    """A ConceptValue from `(id, value, state, missing_reason, source)` selected from a plan's relation; a derived or
    relation concept's `source` is NULL."""
    identifier, value, state, reason, source = row
    sourceless = plan.derivation is not None or plan.relation is not None
    if not isinstance(identifier, int) or isinstance(source, int) == sourceless:
        raise TypeError(f'unexpected relation row {row!r}')
    return ConceptValue(
        id=identifier,
        wave=plan.wave,
        value=float(value) if isinstance(value, (int, float)) else None,
        state=str(state) if state is not None else None,
        missing_reason=MissingReason(str(reason)) if reason is not None else None,
        source=plan.sources[source] if isinstance(source, int) else None,
    )


def _classify(
    plan: ValuePlan, index: int, source: Source, parameters: dict[str, Parameter], prefix: str
) -> tuple[str, str]:
    """SQL for a source's missing reason and state over its raw `value`; adds the state labels to `parameters`."""
    missing = ', '.join(str(int(code)) for code in sorted(source.missing))
    reasons = [f"WHEN value IS NULL{f' OR value IN ({missing})' if missing else ''} THEN 'missing_code'"]
    state = 'NULL'
    if plan.kind is Kind.CATEGORY:
        codes = sorted(source.codes.items())
        mapped = ', '.join(str(int(code)) for code, _ in codes)
        reasons.append(f"WHEN value NOT IN ({mapped}) THEN 'unmapped'" if codes else "WHEN TRUE THEN 'unmapped'")
        if codes:
            branches: list[str] = []
            for position, (code, key) in enumerate(codes):
                parameters[f'{prefix}s{index}_state{position}'] = key
                branches.append(f'WHEN {int(code)} THEN ${prefix}s{index}_state{position}')
            state = f'CASE value {" ".join(branches)} END'
    if plan.minimum is not None:
        reasons.append(f"WHEN value < ${prefix}minimum THEN 'out_of_range'")
    if plan.maximum is not None:
        reasons.append(f"WHEN value > ${prefix}maximum THEN 'out_of_range'")
    return f'CASE {" ".join(reasons)} END', state


def _quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'
