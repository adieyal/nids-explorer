"""Conditions and values of a ground predicate as DuckDB SQL over reading CTEs (docs/design/phase5.md §3.2).

Each reading is a CTE with one row per person, `pid, reason, state, value`, with `state` and `value` read only when
`reason` is NULL. A condition is TRUE, FALSE or NULL (unknown) exactly as `evaluate` is: SQL's `AND`, `OR` and `NOT`
over those are Kleene's (docs/adr/0004-predicates-three-valued-logic.md), and a value is NULL whenever the evaluator's
is missing.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import assert_never

from explorer.modules.language import (
    And,
    Arithmetic,
    Call,
    Compare,
    Every,
    Exists,
    FixedWave,
    Function,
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
from explorer.persistence.duckdb.concepts.values import Parameter

type LeafKey = tuple[str, int | Observed]
"""A reading CTE: a concept in a wave, or its first or last observed value."""

RELATIONS = {
    Relation.EQUAL: '=',
    Relation.NOT_EQUAL: '<>',
    Relation.LESS: '<',
    Relation.AT_MOST: '<=',
    Relation.GREATER: '>',
    Relation.AT_LEAST: '>=',
}
OPERATORS = {Operator.ADD: '+', Operator.SUBTRACT: '-', Operator.MULTIPLY: '*'}


def leaf_key(concept: str, at: WaveRef, view_wave: int) -> LeafKey:
    """The CTE a ground reading reads; raises `ValueError` for a wave variable (ground the predicate first)."""
    match at:
        case ViewWave():
            return concept, view_wave
        case FixedWave(number):
            return concept, number
        case ObservedWave(which):
            return concept, which
        case WaveVar(name):
            raise ValueError(f'wave variable {name!r} is not ground')
        case PreviousWave():
            raise NotImplementedError('previous waves are phase 6 (P6-6)')
        case _:
            assert_never(at)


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
        case InStates(of=Relative()) | InRange(of=Relative()) | IsMissing(of=Relative()):
            raise NotImplementedError('relative conditions are phase 6 (P6-6)')
        case InStates(concept, states, at):
            leaf = leaves[leaf_key(concept, at, view_wave)]
            listed = ', '.join(parameter(parameters, state) for state in states)
            return f'CASE WHEN {leaf}.reason IS NULL THEN {leaf}.state IN ({listed}) END'
        case InRange(concept, minimum, maximum, upper_inclusive, at):
            leaf = leaves[leaf_key(concept, at, view_wave)]
            bounds = ['TRUE']
            if minimum is not None:
                bounds.append(f'{leaf}.value >= {parameter(parameters, minimum)}')
            if maximum is not None:
                bounds.append(f'{leaf}.value {"<=" if upper_inclusive else "<"} {parameter(parameters, maximum)}')
            return f'CASE WHEN {leaf}.reason IS NULL THEN {" AND ".join(bounds)} END'
        case IsMissing(concept, reasons, at):
            leaf = leaves[leaf_key(concept, at, view_wave)]
            if not reasons:
                return f'{leaf}.reason IS NOT NULL'
            listed = ', '.join(parameter(parameters, reason) for reason in reasons)
            return f'coalesce({leaf}.reason IN ({listed}), FALSE)'
        case Compare(left, relation, right):
            first = value(left, view_wave, leaves, categories, parameters)
            second = value(right, view_wave, leaves, categories, parameters)
            return f'({first}) {RELATIONS[relation]} ({second})'
        case Moved():
            raise NotImplementedError('moved is phase 6 (P6-6)')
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
        case Reading(of=Relative()):
            raise NotImplementedError('relative readings are phase 6 (P6-6)')
        case Reading(concept, at):
            leaf = leaves[leaf_key(concept, at, view_wave)]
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
        case Overlap():
            raise NotImplementedError('resident_overlap is phase 6 (P6-6)')
        case _:
            assert_never(expression)


def parameter(parameters: dict[str, Parameter], item: str | float) -> str:
    name = f'c{len(parameters)}'
    parameters[name] = item
    return f'${name}'
