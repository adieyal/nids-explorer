"""Conditions and values of a ground predicate as DuckDB SQL over reading CTEs (docs/design/phase5.md §3.2).

Each reading is a CTE with one row per person, `pid, reason, state, value`, with `state` and `value` read only when
`reason` is NULL. A condition is TRUE, FALSE or NULL (unknown) exactly as `evaluate` is: SQL's `AND`, `OR` and `NOT`
over those are Kleene's (docs/adr/0004-predicates-three-valued-logic.md), and a value is NULL whenever the evaluator's
is missing.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import assert_never

from explorer.modules.concepts import Entity, MissingReason, ValuePlan
from explorer.modules.language import (
    And,
    Arithmetic,
    Call,
    Compare,
    Every,
    Exists,
    FixedWave,
    Function,
    HouseholdWave,
    InRange,
    InStates,
    IsMissing,
    Members,
    Moved,
    Not,
    Number,
    Observed,
    ObservedWave,
    Operator,
    Or,
    Overlap,
    Predicate,
    PreviousWave,
    Reading,
    Relation,
    Relative,
    Value,
    ViewWave,
    WaveRef,
    WaveVar,
)
from explorer.persistence.duckdb.concepts.values import Parameter, relation
from explorer.persistence.duckdb.households.graph import KIN_SQL, LINKS_SQL, RESIDENT_SQL


@dataclass(frozen=True)
class HouseholdPair:
    """The household CTE for two ground waves: `moved` and `overlap` of the person's households there."""

    first: int
    second: int


type LeafKey = tuple[str, int | Observed] | tuple[str, int, Relative] | HouseholdPair
"""A CTE a ground predicate reads: a concept in a wave, its first or last observed value, a relative's concept in a
wave, or the households of a pair of waves."""

RELATIONS = {
    Relation.EQUAL: '=',
    Relation.NOT_EQUAL: '<>',
    Relation.LESS: '<',
    Relation.AT_MOST: '<=',
    Relation.GREATER: '>',
    Relation.AT_LEAST: '>=',
}
OPERATORS = {Operator.ADD: '+', Operator.SUBTRACT: '-', Operator.MULTIPLY: '*'}


def leaf_key(concept: str, at: WaveRef, view_wave: int, of: Relative | None = None) -> LeafKey:
    """The CTE a ground reading reads; raises `ValueError` for a wave variable (ground the predicate first). A
    relative's reading is at one wave, never a first or last observed one."""
    match at:
        case ViewWave():
            wave = view_wave
        case FixedWave(number):
            wave = number
        case ObservedWave(which):
            if of is not None:
                raise ValueError(
                    f'{of.value}.{concept} cannot be read at {which.value}: a relative is read at one wave'
                )
            return concept, which
        case WaveVar(name):
            raise ValueError(f'wave variable {name!r} is not ground')
        case PreviousWave():
            wave = view_wave - 1
            if wave < 1:
                raise ValueError(f'{concept}@previous reads before wave 1; the wave has no previous wave')
        case _:
            assert_never(at)
    return (concept, wave) if of is None else (concept, wave, of)


def household_wave(at: HouseholdWave, view_wave: int) -> int:
    """The wave a ground household is taken at; `previous` of wave 1 is wave 0, which holds no household."""
    match at:
        case ViewWave():
            return view_wave
        case FixedWave(number):
            return number
        case PreviousWave():
            return view_wave - 1
        case WaveVar(name):
            raise ValueError(f'wave variable {name!r} is not ground')
        case _:
            assert_never(at)


def relative_reading(
    plan: ValuePlan, population: str, key: str, stem: str, relative: Relative, parameters: dict[str, Parameter]
) -> str:
    """SQL selecting `{key}, reason, state, value` for each row of `population`: the person's mother's, father's or
    partner's reading of the plan's concept in the plan's wave (§2.3, §9.1).

    The reason is `no_record` when the person has no `person_wave` row in the wave, `no_relative` when none is linked,
    else the relative's own: `no_record` when they have no value, `not_collected` for a plan that is not collected. A
    household concept is read for the relative's resident household. Parameter names start with `stem`.
    """
    parameters[f'{stem}wave'] = plan.wave
    parameters[f'{stem}no_record'] = MissingReason.NO_RECORD.value
    parameters[f'{stem}no_relative'] = MissingReason.NO_RELATIVE.value
    joins = (
        f'LEFT JOIN person_wave own ON own.pid = p.{key} AND own.wave = ${stem}wave '
        f'LEFT JOIN ({KIN_SQL}) kin ON kin.pid = p.{key} AND kin.wave = ${stem}wave '
        f"AND kin.relative = '{relative.value}'"
    )
    unlinked = f'WHEN own.pid IS NULL THEN ${stem}no_record WHEN kin.kin_pid IS NULL THEN ${stem}no_relative'
    if not plan.collected:
        parameters[f'{stem}not_collected'] = MissingReason.NOT_COLLECTED.value
        return (
            f'SELECT p.{key}, CASE {unlinked} ELSE ${stem}not_collected END AS reason, NULL AS state, '
            f'NULL::DOUBLE AS value FROM {population} p {joins}'
        )
    values = relation(plan, None, prefix=stem)
    parameters.update(values.parameters)
    if plan.entity is Entity.PERSON:
        who = 'kin.kin_pid'
    else:
        joins += f' LEFT JOIN person_wave kin_row ON kin_row.pid = kin.kin_pid AND kin_row.wave = ${stem}wave'
        who = 'kin_row.hhid'
    return (
        f'SELECT p.{key}, CASE {unlinked} WHEN v.id IS NULL THEN ${stem}no_record ELSE v.missing_reason END AS reason, '
        'CASE WHEN v.missing_reason IS NULL THEN v.state END AS state, '
        f'CASE WHEN v.missing_reason IS NULL THEN v.value END AS value '
        f'FROM {population} p {joins} LEFT JOIN ({values.sql}) v ON v.id = {who}'
    )


def household_tables(
    pairs: Iterable[HouseholdPair], key: str, parameters: dict[str, Parameter], prefix: str = ''
) -> tuple[list[str], dict[LeafKey, str]]:
    """The CTEs for `pairs` over a `population` CTE of `key`: `resident` and `links` (once), then one `h{n}` per pair
    with `key, moved, overlap`, and the name of each pair's CTE. Parameter names start with `prefix`.

    `moved` is FALSE for equal waves, else NULL when a household is missing, else not a continuation (§2.3);
    `overlap` is NULL when a household is missing, `1` for equal waves, else the share of the first argument's
    household found in the second, `0` when they share nobody.
    """
    ordered = sorted(set(pairs), key=lambda pair: (pair.first, pair.second))
    if not ordered:
        return [], {}
    tables = [f'resident AS ({RESIDENT_SQL})', f'links AS ({LINKS_SQL})']
    names: dict[LeafKey, str] = {}
    for index, pair in enumerate(ordered):
        name = f'h{index}'
        stem = f'{prefix}{name}_'
        parameters[f'{stem}first'] = pair.first
        parameters[f'{stem}second'] = pair.second
        present = 'x.hhid IS NOT NULL AND y.hhid IS NOT NULL'
        if pair.first == pair.second:
            moved, overlap = 'FALSE', f'CASE WHEN {present} THEN 1.0 END'
            link = 'FALSE'
        else:
            parameters[f'{stem}earlier'] = min(pair.first, pair.second)
            parameters[f'{stem}later'] = max(pair.first, pair.second)
            earlier, later, residents = ('x', 'y', 'first') if pair.first < pair.second else ('y', 'x', 'second')
            link = (
                f'l.first_wave = ${stem}earlier AND l.second_wave = ${stem}later '
                f'AND l.first_hhid = {earlier}.hhid AND l.second_hhid = {later}.hhid'
            )
            moved = f'CASE WHEN {present} THEN NOT coalesce(l.continues, FALSE) END'
            overlap = (
                f'CASE WHEN {present} THEN CASE WHEN l.shared IS NULL THEN 0.0 '
                f'ELSE l.shared::DOUBLE / l.{residents}_residents END END'
            )
        tables.append(
            f'{name} AS (SELECT p.{key} AS {key}, {moved} AS moved, {overlap} AS overlap FROM population p '
            f'LEFT JOIN resident x ON x.pid = p.{key} AND x.wave = ${stem}first '
            f'LEFT JOIN resident y ON y.pid = p.{key} AND y.wave = ${stem}second '
            f'LEFT JOIN links l ON {link})'
        )
        names[pair] = name
    return tables, names


def condition(
    predicate: Predicate,
    view_wave: int,
    leaves: Mapping[LeafKey, str],
    categories: frozenset[str],
    parameters: dict[str, Parameter],
) -> str:
    """A SQL boolean for a ground predicate; `leaves` names each reading's CTE and `categories` holds the category
    concepts, whose readings are states rather than numbers."""
    match predicate:
        case And(children):
            if not children:
                raise ValueError('an AND needs at least one condition')
            return ' AND '.join(
                f'({condition(child, view_wave, leaves, categories, parameters)})' for child in children
            )
        case Or(children):
            if not children:
                raise ValueError('an OR needs at least one condition')
            return ' OR '.join(f'({condition(child, view_wave, leaves, categories, parameters)})' for child in children)
        case Not(child):
            return f'NOT ({condition(child, view_wave, leaves, categories, parameters)})'
        case InStates(concept, states, at, of=relative):
            leaf = leaves[leaf_key(concept, at, view_wave, relative)]
            listed = ', '.join(parameter(parameters, state) for state in states)
            return f'CASE WHEN {leaf}.reason IS NULL THEN {leaf}.state IN ({listed}) END'
        case InRange(concept, minimum, maximum, upper_inclusive, at, of=relative):
            leaf = leaves[leaf_key(concept, at, view_wave, relative)]
            bounds = ['TRUE']
            if minimum is not None:
                bounds.append(f'{leaf}.value >= {parameter(parameters, minimum)}')
            if maximum is not None:
                bounds.append(f'{leaf}.value {"<=" if upper_inclusive else "<"} {parameter(parameters, maximum)}')
            return f'CASE WHEN {leaf}.reason IS NULL THEN {" AND ".join(bounds)} END'
        case IsMissing(concept, reasons, at, of=relative):
            leaf = leaves[leaf_key(concept, at, view_wave, relative)]
            if not reasons:
                return f'{leaf}.reason IS NOT NULL'
            listed = ', '.join(parameter(parameters, reason) for reason in reasons)
            return f'coalesce({leaf}.reason IN ({listed}), FALSE)'
        case Compare(left, relation, right):
            first = value(left, view_wave, leaves, categories, parameters)
            second = value(right, view_wave, leaves, categories, parameters)
            return f'({first}) {RELATIONS[relation]} ({second})'
        case Moved(first, second):
            return f'{leaves[HouseholdPair(household_wave(first, view_wave), household_wave(second, view_wave))]}.moved'
        case Exists() | Every():
            raise ValueError('a quantifier is not ground; ground the predicate first')
        case _:
            assert_never(predicate)


def value(
    expression: Value,
    view_wave: int,
    leaves: Mapping[LeafKey, str],
    categories: frozenset[str],
    parameters: dict[str, Parameter],
) -> str:
    """A SQL value that is NULL wherever the evaluator's value is missing; division by zero is NULL."""
    match expression:
        case Reading(concept, at, of=relative):
            leaf = leaves[leaf_key(concept, at, view_wave, relative)]
            column = 'state' if concept in categories else 'value'
            return f'CASE WHEN {leaf}.reason IS NULL THEN {leaf}.{column} END'
        case Number(number):
            return f'{parameter(parameters, number)}::DOUBLE'
        case Arithmetic(operator, left, right):
            first = value(left, view_wave, leaves, categories, parameters)
            second = value(right, view_wave, leaves, categories, parameters)
            if operator is Operator.DIVIDE:
                return f'CASE WHEN ({second}) = 0 THEN NULL ELSE ({first}) / ({second}) END'
            return f'({first}) {OPERATORS[operator]} ({second})'
        case Call(function, arguments):
            operand = value(arguments[0], view_wave, leaves, categories, parameters)
            match function:
                case Function.ABS:
                    return f'abs({operand})'
                case Function.ROUND:
                    digits = arguments[1]
                    if not isinstance(digits, Number):
                        raise ValueError('round needs a number of digits')
                    return f'round({operand}, {int(digits.value)})'
                case Function.MIN | Function.MAX:
                    other = value(arguments[1], view_wave, leaves, categories, parameters)
                    name = 'least' if function is Function.MIN else 'greatest'
                    # least and greatest skip NULLs; a missing operand makes the evaluator's result missing.
                    missing = f'({operand}) IS NULL OR ({other}) IS NULL'
                    return f'CASE WHEN {missing} THEN NULL ELSE {name}({operand}, {other}) END'
                case _:
                    assert_never(function)
        case Members():
            raise ValueError('member aggregates are read through a derived concept, not compiled into a rule')
        case Overlap(first, second):
            pair = HouseholdPair(household_wave(first.at, view_wave), household_wave(second.at, view_wave))
            return f'{leaves[pair]}.overlap'
        case _:
            assert_never(expression)


def parameter(parameters: dict[str, Parameter], item: str | float) -> str:
    name = f'c{len(parameters)}'
    parameters[name] = item
    return f'${name}'
