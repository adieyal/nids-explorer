"""Kind, unit, entity, states and waves of a derived concept definition (docs/adr/0014-derived-concepts.md,
docs/design/phase5.md §5.2); user mistakes are reported, never raised."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from itertools import pairwise
from typing import assert_never

from .checks import ConceptTerms, Entity, Issue, Kind, ValidationReport, check, check_value
from .definitions import Bin, Bins, Definition, Flag, Formula, Group, Recode
from .formatting import format_value
from .tree import (
    WAVES,
    Aggregate,
    And,
    Arithmetic,
    Call,
    Compare,
    Every,
    Exists,
    Function,
    InRange,
    InStates,
    IsMissing,
    Members,
    Moved,
    Not,
    Number,
    Operator,
    Or,
    Overlap,
    Predicate,
    Reading,
    Relative,
    Value,
    ViewWave,
)

MAX_GROUPS = 24
FLAG_STATES = (('yes', 'yes'), ('no', 'no'))


@dataclass(frozen=True)
class Inferred:
    """`states` are `(key, label)` pairs for a category, in order; a label defaults to its key."""

    kind: Kind
    unit: str
    entity: Entity
    states: tuple[tuple[str, str], ...]
    waves: frozenset[int]


@dataclass(frozen=True)
class _Quantity:
    kind: Kind
    unit: str
    literal: bool


def infer(
    definition: Definition, concepts: Mapping[str, ConceptTerms], missing_reasons: frozenset[str]
) -> tuple[Inferred | None, ValidationReport]:
    """What the definition yields, or `None` with the errors that stop it; `concepts` holds every known input."""
    match definition:
        case Formula(expression):
            report = check_value(expression, concepts, missing_reasons)
            if report.errors:
                return None, report
            errors: list[Issue] = []
            quantity = _quantity(expression, concepts, errors)
            if quantity is None or errors:
                return None, ValidationReport((*report.errors, *errors), report.warnings)
            readings = list(_readings(expression, outside_members=True))
            entity = _entity(readings, concepts)
            return Inferred(quantity.kind, quantity.unit, entity, (), _waves(expression, concepts)), report
        case Flag(predicate):
            report = check(predicate, concepts, missing_reasons, definition=True)
            if report.errors:
                return None, report
            readings = list(_predicate_readings(predicate, outside_members=True))
            entity = _entity(readings, concepts)
            waves = _predicate_waves(predicate, concepts)
            return Inferred(Kind.CATEGORY, '', entity, FLAG_STATES, waves), report
        case Recode(concept, groups, drop):
            return _recode(concept, groups, drop, concepts)
        case Bins(concept, bins):
            return _bins(concept, bins, concepts)
        case _:
            assert_never(definition)


def _input(concept: str, concepts: Mapping[str, ConceptTerms], errors: list[Issue]) -> ConceptTerms | None:
    terms = concepts.get(concept)
    if terms is None:
        errors.append(Issue(concept, f'no concept is called {concept!r}', ()))
    return terms


def _keys(keys: list[str], what: str, errors: list[Issue]) -> None:
    if not 1 <= len(keys) <= MAX_GROUPS:
        errors.append(Issue(None, f'a {what} has 1 to {MAX_GROUPS} entries', ()))
    seen: set[str] = set()
    for index, key in enumerate(keys):
        if key in seen:
            errors.append(Issue(None, f'the key {key!r} is used twice', (index,)))
        seen.add(key)


def _recode(
    concept: str, groups: tuple[Group, ...], drop: tuple[str, ...], concepts: Mapping[str, ConceptTerms]
) -> tuple[Inferred | None, ValidationReport]:
    errors: list[Issue] = []
    terms = _input(concept, concepts, errors)
    _keys([group.key for group in groups], 'recode', errors)
    if terms is not None and terms.kind is not Kind.CATEGORY:
        errors.append(Issue(concept, f'{concept} is not a category concept; recode needs a category', ()))
    elif terms is not None:
        placed: set[str] = set()
        listed = [(index, group.states) for index, group in enumerate(groups)] + [(None, drop)]
        for index, states in listed:
            path = () if index is None else (index,)
            for state in states:
                if state not in terms.states:
                    errors.append(Issue(concept, f'{concept} has no state {state!r}', path))
                elif state in placed:
                    errors.append(Issue(concept, f'state {state!r} is in more than one group', path))
                placed.add(state)
        unassigned = sorted(terms.states - placed)
        if unassigned:
            errors.append(
                Issue(concept, f'{concept} states not assigned to a group or drop: {", ".join(unassigned)}', ())
            )
    if errors or terms is None:
        return None, ValidationReport(tuple(errors), ())
    labelled = tuple((group.key, group.label or group.key) for group in groups)
    return Inferred(Kind.CATEGORY, '', terms.entity, labelled, terms.waves), ValidationReport((), ())


def _bins(
    concept: str, bins: tuple[Bin, ...], concepts: Mapping[str, ConceptTerms]
) -> tuple[Inferred | None, ValidationReport]:
    errors: list[Issue] = []
    terms = _input(concept, concepts, errors)
    _keys([item.key for item in bins], 'bins definition', errors)
    if terms is not None and terms.kind is Kind.CATEGORY:
        errors.append(Issue(concept, f'{concept} is a category concept; bins need a number or money concept', ()))
    for index, item in enumerate(bins):
        if item.minimum is not None and item.maximum is not None and item.minimum > item.maximum:
            errors.append(Issue(concept, f'bin {item.key!r} has its minimum above its maximum', (index,)))
    for index, (current, following) in enumerate(pairwise(bins)):
        if (
            current.maximum is None
            or following.minimum is None
            or following.minimum < current.maximum
            or (following.minimum == current.maximum and current.upper_inclusive)
        ):
            message = f'bins {current.key!r} and {following.key!r} overlap or are out of order'
            errors.append(Issue(concept, message, (index + 1,)))
    if errors or terms is None:
        return None, ValidationReport(tuple(errors), ())
    states = tuple((item.key, item.label or item.key) for item in bins)
    return Inferred(Kind.CATEGORY, '', terms.entity, states, terms.waves), ValidationReport((), ())


def _named(value: Value, quantity: _Quantity) -> str:
    unit = quantity.unit or 'no unit'
    return f'{format_value(value)} ({unit})'


def _quantity(value: Value, concepts: Mapping[str, ConceptTerms], errors: list[Issue]) -> _Quantity | None:
    """The kind and unit of a formula (docs/design/phase5.md §5.2's table); `None` after recording an error."""
    match value:
        case Reading(of=Relative()):
            raise NotImplementedError('relative readings are phase 6 (P6-5)')
        case Reading(concept):
            terms = concepts[concept]
            if terms.kind is Kind.CATEGORY:
                errors.append(Issue(concept, f'{concept} is a category; a formula needs numbers', ()))
                return None
            return _Quantity(terms.kind, terms.unit, False)
        case Number():
            return _Quantity(Kind.NUMBER, '', True)
        case Arithmetic(operator, left, right):
            first, second = _quantity(left, concepts, errors), _quantity(right, concepts, errors)
            if first is None or second is None:
                return None
            match operator:
                case Operator.ADD | Operator.SUBTRACT:
                    return _same_unit(left, first, right, second, errors)
                case Operator.MULTIPLY:
                    if first.literal or second.literal:
                        kept = second if first.literal else first
                        return _Quantity(kept.kind, kept.unit, first.literal and second.literal)
                    return _Quantity(Kind.NUMBER, _product(first.unit, second.unit), False)
                case Operator.DIVIDE:
                    if second.literal:
                        return _Quantity(first.kind, first.unit, first.literal)
                    if first.unit == second.unit:
                        return _Quantity(Kind.NUMBER, '', False)
                    return _Quantity(first.kind, _quotient(first.unit, second.unit), False)
                case _:
                    assert_never(operator)
        case Call(function, arguments):
            if function in (Function.MIN, Function.MAX):
                first, second = (_quantity(argument, concepts, errors) for argument in arguments)
                if first is None or second is None:
                    return None
                return _same_unit(arguments[0], first, arguments[1], second, errors)
            return _quantity(arguments[0], concepts, errors)
        case Members(aggregate, _, of):
            if aggregate is Aggregate.COUNT or of is None:
                return _Quantity(Kind.NUMBER, 'people', False)
            inner = _quantity(of, concepts, errors)
            return None if inner is None else _Quantity(inner.kind, inner.unit, False)
        case Overlap():
            raise NotImplementedError('resident_overlap is phase 6 (P6-5)')
        case _:
            assert_never(value)


def _same_unit(left: Value, first: _Quantity, right: Value, second: _Quantity, errors: list[Issue]) -> _Quantity | None:
    kind = Kind.MONEY if Kind.MONEY in (first.kind, second.kind) else Kind.NUMBER
    if first.literal or second.literal:
        return _Quantity(kind, second.unit if first.literal else first.unit, first.literal and second.literal)
    if first.unit != second.unit:
        message = f'{_named(left, first)} and {_named(right, second)} have different units'
        errors.append(Issue(None, message, ()))
        return None
    return _Quantity(kind, first.unit, False)


def _product(first: str, second: str) -> str:
    if not first or not second:
        return first or second
    return f'{first} \N{MULTIPLICATION SIGN} {second}'


def _quotient(first: str, second: str) -> str:
    if not second:
        return first
    return f'{first or "1"} / {second}'


def _entity(readings: list[Reading], concepts: Mapping[str, ConceptTerms]) -> Entity:
    """Person if any reading outside a member aggregate is a person concept; otherwise household."""
    if any(concepts[reading.concept].entity is Entity.PERSON for reading in readings):
        return Entity.PERSON
    return Entity.HOUSEHOLD


def _waves(value: Value, concepts: Mapping[str, ConceptTerms]) -> frozenset[int]:
    return _bound_waves(_readings(value, outside_members=False), concepts)


def _predicate_waves(predicate: Predicate, concepts: Mapping[str, ConceptTerms]) -> frozenset[int]:
    return _bound_waves(_predicate_readings(predicate, outside_members=False), concepts)


def _bound_waves(readings: Iterator[Reading], concepts: Mapping[str, ConceptTerms]) -> frozenset[int]:
    """The waves in which every view-wave reading's concept is bound; fixed, observed and variable readings don't
    restrict them."""
    waves = frozenset(WAVES)
    for reading in readings:
        if isinstance(reading.at, ViewWave):
            waves &= concepts[reading.concept].waves
    return waves


def _readings(value: Value, *, outside_members: bool) -> Iterator[Reading]:
    match value:
        case Reading(of=Relative()):
            raise NotImplementedError('relative readings are phase 6 (P6-5)')
        case Reading():
            yield value
        case Number():
            return
        case Arithmetic(_, left, right):
            yield from _readings(left, outside_members=outside_members)
            yield from _readings(right, outside_members=outside_members)
        case Call(_, arguments):
            for argument in arguments:
                yield from _readings(argument, outside_members=outside_members)
        case Members(_, where, of):
            if outside_members:
                return
            if where is not None:
                yield from _predicate_readings(where, outside_members=False)
            if of is not None:
                yield from _readings(of, outside_members=False)
        case Overlap():
            raise NotImplementedError('resident_overlap is phase 6 (P6-5)')
        case _:
            assert_never(value)


def _predicate_readings(predicate: Predicate, *, outside_members: bool) -> Iterator[Reading]:
    match predicate:
        case And(children) | Or(children):
            for child in children:
                yield from _predicate_readings(child, outside_members=outside_members)
        case Not(child) | Exists(_, _, child) | Every(_, _, child):
            yield from _predicate_readings(child, outside_members=outside_members)
        case InStates(of=Relative()) | InRange(of=Relative()) | IsMissing(of=Relative()):
            raise NotImplementedError('relative conditions are phase 6 (P6-5)')
        case InStates(concept, _, at) | InRange(concept, _, _, _, at) | IsMissing(concept, _, at):
            yield Reading(concept, at)
        case Compare(left, _, right):
            yield from _readings(left, outside_members=outside_members)
            yield from _readings(right, outside_members=outside_members)
        case Moved():
            raise NotImplementedError('moved is phase 6 (P6-5)')
        case _:
            assert_never(predicate)
