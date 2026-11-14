"""Grounding: quantifiers expanded over fixed waves, so the existing compiler runs temporal rules
(docs/adr/0013-temporal-rules-semantics-and-compilation.md, docs/design/phase5.md §3.1)."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from itertools import product
from typing import assert_never

from .definitions import Bins, Definition, Flag, Formula, Recode
from .tree import (
    WAVES,
    And,
    Arithmetic,
    Call,
    Compare,
    Every,
    Exists,
    FixedWave,
    InRange,
    InStates,
    IsMissing,
    Members,
    Moved,
    Not,
    Number,
    ObservedWave,
    Or,
    Order,
    Overlap,
    Predicate,
    PreviousWave,
    Reading,
    Relative,
    Value,
    ViewWave,
    WaveOrder,
    WaveRef,
    WaveTerm,
    WaveVar,
    conditions,
)


def ground(predicate: Predicate, view_wave: int) -> Predicate | bool:
    """`predicate` with each quantifier replaced by the OR (exists) or AND (every) of its body over the assignments,
    wave variables substituted with fixed waves, and constants folded: an empty exists is `False`, an empty every is
    `True`; `False` drops out of an OR and makes an AND `False`, and dually. The result has no quantifiers and no wave
    variables; it may hold observed-wave readings and comparisons. Raises `ValueError` for an unbound variable."""
    return _ground(predicate, view_wave, {})


def assignments(
    variables: tuple[str, ...], constraints: tuple[WaveOrder, ...], view_wave: int, environment: Mapping[str, int]
) -> Iterator[dict[str, int]]:
    """The environments, in lexicographic order of `variables`, that satisfy every constraint."""
    for waves in product(WAVES, repeat=len(variables)):
        inner = {**environment, **dict(zip(variables, waves, strict=True))}
        if all(_holds(constraint, view_wave, inner) for constraint in constraints):
            yield inner


def readings(predicate: Predicate, view_wave: int) -> frozenset[tuple[str, int]]:
    """Every `(concept, wave)` the ground rule reads when `view_wave` is viewed; an observed-wave reading reads all
    four waves of its concept, and a member aggregate reads its members' concepts in the view wave."""
    grounded = ground(predicate, view_wave)
    if isinstance(grounded, bool):
        return frozenset()
    found: set[tuple[str, int]] = set()
    for condition in conditions(grounded):
        match condition:
            case InStates(of=Relative()) | InRange(of=Relative()) | IsMissing(of=Relative()):
                raise NotImplementedError('relative conditions are phase 6 (P6-5)')
            case InStates(concept, _, at) | InRange(concept, _, _, _, at) | IsMissing(concept, _, at):
                found.update(_waves(concept, at, view_wave))
            case Compare(left, _, right):
                found.update(_value_readings(left, view_wave))
                found.update(_value_readings(right, view_wave))
            case Moved():
                raise NotImplementedError('moved is phase 6 (P6-5)')
            case _:
                assert_never(condition)
    return frozenset(found)


def definition_readings(definition: Definition, view_wave: int) -> frozenset[tuple[str, int]]:
    """Every `(concept, wave)` a derived concept's definition reads for its value in `view_wave`, as `readings` counts
    them; a recode or bins reads its input in that wave."""
    match definition:
        case Formula(expression):
            return frozenset(_value_readings(expression, view_wave))
        case Flag(predicate):
            return readings(predicate, view_wave)
        case Recode(concept) | Bins(concept):
            return frozenset({(concept, view_wave)})
        case _:
            assert_never(definition)


def _waves(concept: str, at: WaveRef, view_wave: int) -> Iterator[tuple[str, int]]:
    match at:
        case ViewWave():
            yield concept, view_wave
        case FixedWave(number):
            yield concept, number
        case ObservedWave():
            for wave in WAVES:
                yield concept, wave
        case WaveVar(name):
            raise ValueError(f'wave variable {name!r} is not bound by exists or every')
        case PreviousWave():
            raise NotImplementedError('previous waves are phase 6 (P6-5)')
        case _:
            assert_never(at)


def _value_readings(value: Value, view_wave: int) -> Iterator[tuple[str, int]]:
    match value:
        case Reading(of=Relative()):
            raise NotImplementedError('relative readings are phase 6 (P6-5)')
        case Reading(concept, at):
            yield from _waves(concept, at, view_wave)
        case Number():
            return
        case Arithmetic(_, left, right):
            yield from _value_readings(left, view_wave)
            yield from _value_readings(right, view_wave)
        case Call(_, arguments):
            for argument in arguments:
                yield from _value_readings(argument, view_wave)
        case Members(_, where, of):
            if where is not None:
                yield from readings(where, view_wave)
            if of is not None:
                yield from _value_readings(of, view_wave)
        case Overlap():
            raise NotImplementedError('resident_overlap is phase 6 (P6-5)')
        case _:
            assert_never(value)


def _ground(predicate: Predicate, view_wave: int, environment: Mapping[str, int]) -> Predicate | bool:
    match predicate:
        case And(children):
            return _fold(And, [_ground(child, view_wave, environment) for child in children])
        case Or(children):
            return _fold(Or, [_ground(child, view_wave, environment) for child in children])
        case Not(child):
            grounded = _ground(child, view_wave, environment)
            return (not grounded) if isinstance(grounded, bool) else Not(grounded)
        case InStates(of=Relative()) | InRange(of=Relative()) | IsMissing(of=Relative()):
            raise NotImplementedError('relative conditions are phase 6 (P6-5)')
        case InStates(concept, states, at):
            return InStates(concept, states, _at(at, environment))
        case InRange(concept, minimum, maximum, upper_inclusive, at):
            return InRange(concept, minimum, maximum, upper_inclusive, _at(at, environment))
        case IsMissing(concept, reasons, at):
            return IsMissing(concept, reasons, _at(at, environment))
        case Compare(left, relation, right):
            return Compare(_value(left, environment), relation, _value(right, environment))
        case Moved():
            raise NotImplementedError('moved is phase 6 (P6-5)')
        case Exists(variables, constraints, body):
            return _fold(
                Or,
                [
                    _ground(body, view_wave, inner)
                    for inner in assignments(variables, constraints, view_wave, environment)
                ],
            )
        case Every(variables, constraints, body):
            return _fold(
                And,
                [
                    _ground(body, view_wave, inner)
                    for inner in assignments(variables, constraints, view_wave, environment)
                ],
            )
        case _:
            assert_never(predicate)


def _fold(kind: type[And] | type[Or], children: list[Predicate | bool]) -> Predicate | bool:
    """An AND (or OR) of ground children: the absorbing constant wins, the neutral one drops out, an empty result is
    the neutral constant, one child is that child, and children of the same kind are spliced."""
    absorbing = kind is Or
    kept: list[Predicate] = []
    for child in children:
        if isinstance(child, bool):
            if child is absorbing:
                return absorbing
            continue
        if isinstance(child, kind):
            kept.extend(child.children)
        else:
            kept.append(child)
    if not kept:
        return not absorbing
    return kept[0] if len(kept) == 1 else kind(tuple(kept))


def _at(at: WaveRef, environment: Mapping[str, int]) -> WaveRef:
    if isinstance(at, WaveVar):
        if at.name not in environment:
            raise ValueError(f'wave variable {at.name!r} is not bound by exists or every')
        return FixedWave(environment[at.name])
    return at


def _value(value: Value, environment: Mapping[str, int]) -> Value:
    match value:
        case Reading(of=Relative()):
            raise NotImplementedError('relative readings are phase 6 (P6-5)')
        case Reading(concept, at):
            return Reading(concept, _at(at, environment))
        case Number():
            return value
        case Arithmetic(operator, left, right):
            return Arithmetic(operator, _value(left, environment), _value(right, environment))
        case Call(function, arguments):
            return Call(function, tuple(_value(argument, environment) for argument in arguments))
        case Members():
            return value
        case Overlap():
            raise NotImplementedError('resident_overlap is phase 6 (P6-5)')
        case _:
            assert_never(value)


def term_wave(term: WaveTerm, view_wave: int, environment: Mapping[str, int]) -> int:
    match term:
        case ViewWave():
            return view_wave
        case FixedWave(number):
            return number
        case WaveVar(name):
            if name not in environment:
                raise ValueError(f'wave variable {name!r} is not bound by exists or every')
            return environment[name]
        case _:
            assert_never(term)


def _holds(constraint: WaveOrder, view_wave: int, environment: Mapping[str, int]) -> bool:
    left = term_wave(constraint.left, view_wave, environment)
    right = term_wave(constraint.right, view_wave, environment)
    match constraint.order:
        case Order.BEFORE:
            return left < right
        case Order.NOT_AFTER:
            return left <= right
        case Order.NEXT:
            return right == left + 1
        case _:
            assert_never(constraint.order)
