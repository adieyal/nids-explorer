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
    HouseholdAt,
    HouseholdWave,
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
    ReadingKey,
    Relative,
    Value,
    ViewWave,
    WaveOrder,
    WaveRef,
    WaveTerm,
    WaveVar,
    conditions,
    household_terms,
)


def ground(predicate: Predicate, view_wave: int) -> Predicate | bool:
    """`predicate` with each quantifier replaced by the OR (exists) or AND (every) of its body over the assignments,
    wave variables substituted with fixed waves, `previous` with the wave before `view_wave` (from wave 2), and
    constants folded: `moved` with one wave twice is `False`; an empty exists is `False`, an empty every is `True`;
    `False` drops out of an OR and makes an AND `False`, and dually. The result has no quantifiers and no wave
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


def readings(predicate: Predicate, view_wave: int) -> frozenset[ReadingKey]:
    """Every `(concept, wave)` the ground rule reads when `view_wave` is viewed, and `(concept, wave, relative)` for
    each relative reading; an observed-wave reading reads all four waves of its concept, a member aggregate reads its
    members' concepts in the view wave, and `@previous` in wave 1 reads nothing (there is no wave before it)."""
    grounded = ground(predicate, view_wave)
    if isinstance(grounded, bool):
        return frozenset()
    found: set[ReadingKey] = set()
    for condition in conditions(grounded):
        match condition:
            case InStates(concept, _, at) | InRange(concept, _, _, _, at) | IsMissing(concept, _, at):
                found.update(_waves(concept, at, view_wave, condition.of))
            case Compare(left, _, right):
                found.update(_value_readings(left, view_wave))
                found.update(_value_readings(right, view_wave))
            case Moved():
                pass
            case _:
                assert_never(condition)
    return frozenset(found)


def household_waves(predicate: Predicate, view_wave: int) -> frozenset[int]:
    """The waves at which the ground rule reads the person's resident household, through `moved` and
    `resident_overlap` (docs/design/phase6.md §2.1); `previous` in wave 1 names no wave."""
    grounded = ground(predicate, view_wave)
    if isinstance(grounded, bool):
        return frozenset()
    found = {_household_number(at, view_wave) for at in household_terms(grounded)}
    return frozenset(wave for wave in found if wave in WAVES)


def definition_readings(definition: Definition, view_wave: int) -> frozenset[ReadingKey]:
    """Every reading a derived concept's definition makes for its value in `view_wave`, as `readings` counts them; a
    recode or bins reads its input in that wave."""
    match definition:
        case Formula(expression):
            return frozenset(_value_readings(expression, view_wave))
        case Flag(predicate):
            return readings(predicate, view_wave)
        case Recode(concept) | Bins(concept):
            return frozenset({(concept, view_wave)})
        case _:
            assert_never(definition)


def _key(concept: str, wave: int, of: Relative | None) -> ReadingKey:
    return (concept, wave) if of is None else (concept, wave, of)


def _waves(concept: str, at: WaveRef, view_wave: int, of: Relative | None) -> Iterator[ReadingKey]:
    match at:
        case ViewWave():
            yield _key(concept, view_wave, of)
        case FixedWave(number):
            yield _key(concept, number, of)
        case ObservedWave():
            for wave in WAVES:
                yield _key(concept, wave, of)
        case WaveVar(name):
            raise ValueError(f'wave variable {name!r} is not bound by exists or every')
        case PreviousWave():
            if view_wave - 1 in WAVES:
                yield _key(concept, view_wave - 1, of)
        case _:
            assert_never(at)


def _household_number(at: HouseholdWave, view_wave: int) -> int:
    """The wave of a ground household reference; `previous` in wave 1 is wave 0, which doesn't exist."""
    match at:
        case ViewWave():
            return view_wave
        case FixedWave(number):
            return number
        case PreviousWave():
            return view_wave - 1
        case WaveVar(name):
            raise ValueError(f'wave variable {name!r} is not bound by exists or every')
        case _:
            assert_never(at)


def _value_readings(value: Value, view_wave: int) -> Iterator[ReadingKey]:
    match value:
        case Reading(concept, at):
            yield from _waves(concept, at, view_wave, value.of)
        case Number() | Overlap():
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
        case InStates(concept, states, at):
            return InStates(concept, states, _at(at, view_wave, environment), of=predicate.of)
        case InRange(concept, minimum, maximum, upper_inclusive, at):
            return InRange(concept, minimum, maximum, upper_inclusive, _at(at, view_wave, environment), of=predicate.of)
        case IsMissing(concept, reasons, at):
            return IsMissing(concept, reasons, _at(at, view_wave, environment), of=predicate.of)
        case Compare(left, relation, right):
            return Compare(_value(left, view_wave, environment), relation, _value(right, view_wave, environment))
        case Moved(first, second):
            ground_first = _household(first, view_wave, environment)
            ground_second = _household(second, view_wave, environment)
            if _household_number(ground_first, view_wave) == _household_number(ground_second, view_wave):
                return False  # one household compared with itself (docs/design/phase6.md §2.3)
            return Moved(ground_first, ground_second)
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


def _at(at: WaveRef, view_wave: int, environment: Mapping[str, int]) -> WaveRef:
    """A wave variable becomes its fixed wave, and `previous` the wave before `view_wave` (none in wave 1)."""
    match at:
        case WaveVar(name):
            if name not in environment:
                raise ValueError(f'wave variable {name!r} is not bound by exists or every')
            return FixedWave(environment[name])
        case PreviousWave():
            return FixedWave(view_wave - 1) if view_wave - 1 in WAVES else at
        case ViewWave() | FixedWave() | ObservedWave():
            return at
        case _:
            assert_never(at)


def _household(at: HouseholdWave, view_wave: int, environment: Mapping[str, int]) -> HouseholdWave:
    match at:
        case WaveVar(name):
            if name not in environment:
                raise ValueError(f'wave variable {name!r} is not bound by exists or every')
            return FixedWave(environment[name])
        case PreviousWave():
            return FixedWave(view_wave - 1) if view_wave - 1 in WAVES else at
        case ViewWave() | FixedWave():
            return at
        case _:
            assert_never(at)


def _value(value: Value, view_wave: int, environment: Mapping[str, int]) -> Value:
    match value:
        case Reading(concept, at):
            return Reading(concept, _at(at, view_wave, environment), of=value.of)
        case Number():
            return value
        case Arithmetic(operator, left, right):
            return Arithmetic(operator, _value(left, view_wave, environment), _value(right, view_wave, environment))
        case Call(function, arguments):
            return Call(function, tuple(_value(argument, view_wave, environment) for argument in arguments))
        case Members():
            return value
        case Overlap(first, second):
            return Overlap(
                HouseholdAt(_household(first.at, view_wave, environment)),
                HouseholdAt(_household(second.at, view_wave, environment)),
            )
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
