"""Compiles a validated predicate to DuckDB SQL selecting the people for whom it is TRUE.

The translation is mechanical (docs/adr/0002-plan-in-domain-execute-in-adapter.md). Each `(concept, wave)` the
predicate reads becomes one value per person, from the concept relation of its value plan; a missing value carries its
reason and a SQL `NULL` value, so comparisons against it are `NULL`. SQL's `AND`, `OR` and `NOT` over `TRUE`, `FALSE`
and `NULL` are Kleene's, which ADR 0004 requires, and only rows whose predicate `IS TRUE` are selected.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import assert_never

import duckdb

from explorer.modules.concepts import Entity, MissingReason, ValuePlan
from explorer.modules.language import Compare, Every, Exists
from explorer.modules.rules import And, InRange, InStates, IsMissing, Not, Or, Predicate, wave_number
from explorer.persistence.duckdb.concepts.values import Parameter, relation


@dataclass(frozen=True)
class Selection:
    """SQL selecting `pid`, ascending, with named parameters."""

    sql: str
    parameters: Mapping[str, Parameter]


def selection(
    predicate: Predicate | bool | None, view_wave: int, plans: Mapping[tuple[str, int], ValuePlan]
) -> Selection:
    """The people of `PeopleMatcher.matching_people` as SQL."""
    parameters: dict[str, Parameter] = {'view_wave': view_wave}
    readings = sorted(plans)
    leaves = {reading: f'r{index}' for index, reading in enumerate(readings)}
    tables = ['population AS (SELECT pid FROM person_wave WHERE wave = $view_wave)']
    for reading in readings:
        tables.append(f'{leaves[reading]} AS ({_reading(plans[reading], leaves[reading], parameters)})')
    joins = ''.join(f' JOIN {leaves[reading]} USING (pid)' for reading in readings)
    if predicate is None or isinstance(predicate, bool):
        condition = 'FALSE' if predicate is False else 'TRUE'
    else:
        condition = _condition(predicate, view_wave, leaves, parameters)
    sql = f'WITH {", ".join(tables)} SELECT pid FROM population{joins} WHERE ({condition}) IS TRUE ORDER BY pid'
    return Selection(sql, parameters)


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
        del timeout  # interrupted by a timer from phase 5 P5-4
        compiled = selection(predicate, view_wave, plans)
        with self._connection.cursor() as cursor:
            rows = cursor.execute(compiled.sql, dict(compiled.parameters)).fetchall()
        return tuple(int(row[0]) for row in rows)

    def explain(
        self, predicate: Predicate | bool | None, view_wave: int, plans: Mapping[tuple[str, int], ValuePlan]
    ) -> str:
        raise NotImplementedError('the SQL of a rule is written by phase 5 P5-4')


def _reading(plan: ValuePlan, name: str, parameters: dict[str, Parameter]) -> str:
    """One row per person in the population: `pid, reason, state, value`, with `value` NULL when missing."""
    if not plan.sources:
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


def _condition(
    predicate: Predicate, view_wave: int, leaves: Mapping[tuple[str, int], str], parameters: dict[str, Parameter]
) -> str:
    """A SQL boolean that is TRUE, FALSE or NULL (unknown) exactly as `evaluate` is."""
    match predicate:
        case And(children):
            if not children:
                raise ValueError('an AND needs at least one condition')
            return ' AND '.join(f'({_condition(child, view_wave, leaves, parameters)})' for child in children)
        case Or(children):
            if not children:
                raise ValueError('an OR needs at least one condition')
            return ' OR '.join(f'({_condition(child, view_wave, leaves, parameters)})' for child in children)
        case Not(child):
            return f'NOT ({_condition(child, view_wave, leaves, parameters)})'
        case InStates(concept, states, at):
            leaf = leaves[(concept, wave_number(at, view_wave))]
            listed = ', '.join(_parameter(parameters, state) for state in states)
            return f'CASE WHEN {leaf}.reason IS NULL THEN {leaf}.state IN ({listed}) END'
        case InRange(concept, minimum, maximum, upper_inclusive, at):
            leaf = leaves[(concept, wave_number(at, view_wave))]
            bounds = ['TRUE']
            if minimum is not None:
                bounds.append(f'{leaf}.value >= {_parameter(parameters, minimum)}')
            if maximum is not None:
                bounds.append(f'{leaf}.value {"<=" if upper_inclusive else "<"} {_parameter(parameters, maximum)}')
            return f'CASE WHEN {leaf}.reason IS NULL THEN {" AND ".join(bounds)} END'
        case IsMissing(concept, reasons, at):
            leaf = leaves[(concept, wave_number(at, view_wave))]
            if not reasons:
                return f'{leaf}.reason IS NOT NULL'
            listed = ', '.join(_parameter(parameters, reason) for reason in reasons)
            return f'coalesce({leaf}.reason IN ({listed}), FALSE)'
        case Compare() | Exists() | Every():
            raise NotImplementedError('compiling temporal rules and comparisons is phase 5 P5-4')
        case _:
            assert_never(predicate)


def _parameter(parameters: dict[str, Parameter], value: str | float) -> str:
    name = f'c{len(parameters)}'
    parameters[name] = value
    return f'${name}'
