"""Compiles a ground, validated predicate to DuckDB SQL selecting the people for whom it is TRUE.

The translation is mechanical (docs/adr/0002-plan-in-domain-execute-in-adapter.md). Each `(concept, wave)` the
predicate reads becomes one value per person, from the concept relation of its value plan; a missing value carries its
reason and a SQL `NULL` value, so comparisons against it are `NULL`. A first or last observed reading picks, per person,
the first wave of its concept with a value. SQL's `AND`, `OR` and `NOT` over `TRUE`, `FALSE` and `NULL` are Kleene's,
which ADR 0004 requires, and only rows whose predicate `IS TRUE` are selected (docs/design/phase5.md §3.2).
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
import re
import threading
from typing import assert_never

import duckdb

from explorer.modules.concepts import Entity, Kind, MissingReason, ValuePlan
from explorer.modules.language import (
    WAVES,
    Arithmetic,
    Call,
    Compare,
    InRange,
    InStates,
    IsMissing,
    Members,
    Moved,
    Number,
    Observed,
    ObservedWave,
    Overlap,
    Predicate,
    Reading,
    Relative,
    Value,
    conditions,
)
from explorer.modules.rules import RuleTimeout
from explorer.persistence.duckdb.concepts.values import Parameter, relation
from explorer.persistence.duckdb.expressions import LeafKey, condition


@dataclass(frozen=True)
class Selection:
    """SQL selecting `pid`, ascending, with named parameters."""

    sql: str
    parameters: Mapping[str, Parameter]


def selection(
    predicate: Predicate | bool | None, view_wave: int, plans: Mapping[tuple[str, int], ValuePlan]
) -> Selection:
    """The people of `PeopleMatcher.matching_people` as SQL; `True` and `None` select the population, `False` nobody."""
    parameters: dict[str, Parameter] = {'view_wave': view_wave}
    readings = sorted(plans)
    leaves: dict[LeafKey, str] = {reading: f'r{index}' for index, reading in enumerate(readings)}
    tables = ['population AS (SELECT pid FROM person_wave WHERE wave = $view_wave)']
    for reading in readings:
        tables.append(f'{leaves[reading]} AS ({_reading(plans[reading], leaves[reading], parameters)})')
    joined = [leaves[reading] for reading in readings]
    if predicate is None or isinstance(predicate, bool):
        where = 'FALSE' if predicate is False else 'TRUE'
    else:
        for index, (concept, which) in enumerate(sorted(_observed(predicate))):
            name = f'o{index}'
            order = WAVES if which is Observed.FIRST else tuple(reversed(WAVES))
            tables.append(f'{name} AS ({_observed_reading([leaves[(concept, wave)] for wave in order])})')
            leaves[(concept, which)] = name
            joined.append(name)
        categories = frozenset(concept for (concept, _), plan in plans.items() if plan.kind is Kind.CATEGORY)
        where = condition(predicate, view_wave, leaves, categories, parameters)
    joins = ''.join(f' JOIN {name} USING (pid)' for name in joined)
    sql = f'WITH {", ".join(tables)} SELECT pid FROM population{joins} WHERE ({where}) IS TRUE ORDER BY pid'
    return Selection(sql, parameters)


def explained(compiled: Selection) -> str:
    """The statement with its parameters written as SQL literals, for display only."""
    return re.sub(r'\$(\w+)', lambda match: _literal(compiled.parameters[match.group(1)]), compiled.sql)


class DuckDbPeopleMatcher:
    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection

    def matching_people(
        self,
        predicate: Predicate | bool | None,
        view_wave: int,
        plans: Mapping[tuple[str, int], ValuePlan],
        timeout: float,
    ) -> tuple[int, ...]:
        compiled = selection(predicate, view_wave, plans)
        with self._connection.cursor() as cursor:
            timer = threading.Timer(timeout, cursor.interrupt)
            timer.start()
            try:
                rows = cursor.execute(compiled.sql, dict(compiled.parameters)).fetchall()
            except duckdb.InterruptException as error:
                raise RuleTimeout(timeout) from error
            finally:
                timer.cancel()
        return tuple(int(row[0]) for row in rows)

    def explain(
        self, predicate: Predicate | bool | None, view_wave: int, plans: Mapping[tuple[str, int], ValuePlan]
    ) -> str:
        return explained(selection(predicate, view_wave, plans))


def _reading(plan: ValuePlan, name: str, parameters: dict[str, Parameter]) -> str:
    """One row per person in the population: `pid, reason, state, value`, with `value` NULL when missing."""
    if not plan.collected:
        parameters[f'{name}_absent'] = MissingReason.NOT_COLLECTED.value
        return f'SELECT pid, ${name}_absent AS reason, NULL AS state, NULL::DOUBLE AS value FROM population'
    parameters[f'{name}_absent'] = MissingReason.NO_RECORD.value
    values = relation(plan, None, prefix=f'{name}_')
    parameters.update(values.parameters)
    if plan.entity is Entity.PERSON:
        source = f'population p LEFT JOIN ({values.sql}) v ON v.id = p.pid'
    else:
        parameters[f'{name}_link_wave'] = plan.wave
        source = (
            f'population p LEFT JOIN person_wave link ON link.pid = p.pid AND link.wave = ${name}_link_wave '
            f'LEFT JOIN ({values.sql}) v ON v.id = link.hhid'
        )
    return (
        f'SELECT p.pid, CASE WHEN v.id IS NULL THEN ${name}_absent ELSE v.missing_reason END AS reason, '
        f'v.state, CASE WHEN v.id IS NOT NULL AND v.missing_reason IS NULL THEN v.value END AS value FROM {source}'
    )


def _observed_reading(leaves: list[str]) -> str:
    """The first of `leaves` with a value, per person, or the first leaf when none has one."""
    columns = []
    for column in ('reason', 'state', 'value'):
        cases = ' '.join(f'WHEN {leaf}.reason IS NULL THEN {leaf}.{column}' for leaf in leaves)
        columns.append(f'CASE {cases} ELSE {leaves[0]}.{column} END AS {column}')
    joins = ''.join(f' JOIN {leaf} USING (pid)' for leaf in leaves)
    return f'SELECT pid, {", ".join(columns)} FROM population{joins}'


def _observed(predicate: Predicate) -> set[tuple[str, Observed]]:
    found: set[tuple[str, Observed]] = set()
    for item in conditions(predicate):
        match item:
            case InStates(of=Relative()) | InRange(of=Relative()) | IsMissing(of=Relative()):
                raise NotImplementedError('relative conditions are phase 6 (P6-6)')
            case InStates(concept, _, at) | InRange(concept, _, _, _, at) | IsMissing(concept, _, at):
                if isinstance(at, ObservedWave):
                    found.add((concept, at.which))
            case Compare(left, _, right):
                found.update(_observed_values(left))
                found.update(_observed_values(right))
            case Moved():
                raise NotImplementedError('moved is phase 6 (P6-6)')
            case _:
                assert_never(item)
    return found


def _observed_values(value: Value) -> Iterator[tuple[str, Observed]]:
    match value:
        case Reading(of=Relative()):
            raise NotImplementedError('relative readings are phase 6 (P6-6)')
        case Reading(concept, ObservedWave(which)):
            yield concept, which
        case Reading() | Number() | Members():
            return
        case Overlap():
            raise NotImplementedError('resident_overlap is phase 6 (P6-6)')
        case Arithmetic(_, left, right):
            yield from _observed_values(left)
            yield from _observed_values(right)
        case Call(_, arguments):
            for argument in arguments:
                yield from _observed_values(argument)
        case _:
            assert_never(value)


def _literal(value: Parameter) -> str:
    match value:
        case str():
            return "'" + value.replace("'", "''") + "'"
        case list():
            return '[' + ', '.join(str(item) for item in value) + ']'
        case int() | float():
            return repr(value)
        case _:
            assert_never(value)
