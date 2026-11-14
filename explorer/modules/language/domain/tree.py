"""The syntax tree of rules and derived concept definitions (docs/adr/0004-predicates-three-valued-logic.md,
docs/adr/0013-temporal-rules-semantics-and-compilation.md, docs/design/phase5.md §2.1)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import StrEnum
from typing import assert_never

WAVES = range(1, 5)


@dataclass(frozen=True)
class ViewWave:
    """The wave being viewed, resolved when the predicate is evaluated."""


@dataclass(frozen=True)
class FixedWave:
    number: int


@dataclass(frozen=True)
class WaveVar:
    name: str


class Observed(StrEnum):
    FIRST = 'first'
    LAST = 'last'


@dataclass(frozen=True)
class ObservedWave:
    """The earliest (FIRST) or latest (LAST) wave in which the reading's concept is observed for the person."""

    which: Observed


class Relative(StrEnum):
    """Whose value a relative reading takes (docs/design/phase6.md §2.3)."""

    MOTHER = 'mother'
    FATHER = 'father'
    PARTNER = 'partner'


@dataclass(frozen=True)
class PreviousWave:
    """The survey wave before the wave being read. Concept definitions only (docs/design/phase6.md §2.6)."""


type WaveTerm = ViewWave | FixedWave | WaveVar  # binder terms
type WaveRef = WaveTerm | ObservedWave | PreviousWave  # where a reading is taken
type HouseholdWave = ViewWave | FixedWave | WaveVar | PreviousWave  # where a household is taken
type ReadingKey = tuple[str, int] | tuple[str, int, Relative]  # (concept, wave) or (concept, wave, relative)


class Order(StrEnum):
    BEFORE = '<'
    NOT_AFTER = '<='
    NEXT = '->'  # right = left + 1


@dataclass(frozen=True)
class WaveOrder:
    left: WaveTerm
    order: Order
    right: WaveTerm


@dataclass(frozen=True)
class And:
    children: tuple[Predicate, ...]


@dataclass(frozen=True)
class Or:
    children: tuple[Predicate, ...]


@dataclass(frozen=True)
class Not:
    child: Predicate


@dataclass(frozen=True)
class InStates:
    """A category concept's value is one of `states`."""

    concept: str
    states: tuple[str, ...]
    at: WaveRef
    of: Relative | None = field(default=None, kw_only=True)  # None reads the person


@dataclass(frozen=True)
class InRange:
    """A number or money concept's value lies between the bounds; the lower bound is inclusive, `None` is open."""

    concept: str
    minimum: float | None
    maximum: float | None
    upper_inclusive: bool
    at: WaveRef
    of: Relative | None = field(default=None, kw_only=True)  # None reads the person


@dataclass(frozen=True)
class IsMissing:
    """The concept's value is missing for one of `reasons`; no reasons means any reason."""

    concept: str
    reasons: tuple[str, ...]
    at: WaveRef
    of: Relative | None = field(default=None, kw_only=True)  # None reads the person


@dataclass(frozen=True)
class Exists:
    """The Kleene OR of `body` over the assignments of `variables` (in binding order) that satisfy `constraints`
    (every adjacent pair of each chain)."""

    variables: tuple[str, ...]
    constraints: tuple[WaveOrder, ...]
    body: Predicate


@dataclass(frozen=True)
class Every:
    """The Kleene AND of `body` over the assignments, as for `Exists`."""

    variables: tuple[str, ...]
    constraints: tuple[WaveOrder, ...]
    body: Predicate


@dataclass(frozen=True)
class Reading:
    concept: str
    at: WaveRef
    of: Relative | None = field(default=None, kw_only=True)  # None reads the person


@dataclass(frozen=True)
class Number:
    value: float


class Operator(StrEnum):
    ADD = '+'
    SUBTRACT = '-'
    MULTIPLY = '*'
    DIVIDE = '/'


@dataclass(frozen=True)
class Arithmetic:
    operator: Operator
    left: Value
    right: Value


class Function(StrEnum):
    MIN = 'min'
    MAX = 'max'
    ABS = 'abs'
    ROUND = 'round'


@dataclass(frozen=True)
class Call:
    function: Function
    arguments: tuple[Value, ...]  # round: (value, Number(digits 0–6))


class Aggregate(StrEnum):
    COUNT = 'count'
    SUM = 'sum'
    MEAN = 'mean'
    MIN = 'min'
    MAX = 'max'


@dataclass(frozen=True)
class Members:
    """An aggregate over the household's resident members in the wave; derived concepts only."""

    aggregate: Aggregate
    where: Predicate | None  # COUNT only
    of: Value | None  # SUM, MEAN, MIN and MAX only


@dataclass(frozen=True)
class HouseholdAt:
    """The person's resident household at a wave."""

    at: HouseholdWave


@dataclass(frozen=True)
class Overlap:
    """Share of `first`'s residents who are residents of `second` (docs/design/phase6.md §2.3)."""

    first: HouseholdAt
    second: HouseholdAt


type Value = Reading | Number | Arithmetic | Call | Members | Overlap


class Relation(StrEnum):
    EQUAL = '='
    NOT_EQUAL = '!='
    LESS = '<'
    AT_MOST = '<='
    GREATER = '>'
    AT_LEAST = '>='


@dataclass(frozen=True)
class Compare:
    left: Value
    relation: Relation
    right: Value


@dataclass(frozen=True)
class Moved:
    """The person's resident household at `second` is not the continuation of the one at `first` (docs/design/phase6.md
    §3)."""

    first: HouseholdWave
    second: HouseholdWave


type Condition = InStates | InRange | IsMissing | Compare | Moved
type Quantifier = Exists | Every
type Predicate = And | Or | Not | Condition | Quantifier


def wave_number(at: WaveRef, view_wave: int) -> int:
    """The wave a ground level 1 condition reads, with the view wave resolved to `view_wave`."""
    match at:
        case ViewWave():
            return view_wave
        case FixedWave(number):
            return number
        case WaveVar() | ObservedWave():
            raise ValueError(f'{at} is resolved by grounding and the evaluator, not to one wave')
        case PreviousWave():
            return previous_wave(view_wave)
        case _:
            assert_never(at)


def previous_wave(view_wave: int) -> int:
    """The wave a `@previous` reading takes when `view_wave` is read; wave 1 has none (docs/design/phase6.md §2.6)."""
    if view_wave - 1 not in WAVES:
        raise ValueError(f'wave {view_wave} has no previous wave')
    return view_wave - 1


def conditions(predicate: Predicate) -> Iterator[Condition]:
    """Every condition in the predicate, depth first and into quantifier bodies, repeats included."""
    match predicate:
        case And(children) | Or(children):
            for child in children:
                yield from conditions(child)
        case Not(child):
            yield from conditions(child)
        case Exists(_, _, body) | Every(_, _, body):
            yield from conditions(body)
        case InStates() | InRange() | IsMissing() | Compare() | Moved():
            yield predicate
        case _:
            assert_never(predicate)


def concepts_read(predicate: Predicate) -> frozenset[str]:
    """Every concept key the predicate reads, including in values and member aggregates."""
    found: set[str] = set()
    for condition in conditions(predicate):
        match condition:
            case InStates(concept) | InRange(concept) | IsMissing(concept):
                found.add(concept)
            case Compare(left, _, right):
                found.update(_value_concepts(left))
                found.update(_value_concepts(right))
            case Moved():
                pass
            case _:
                assert_never(condition)
    return frozenset(found)


def value_concepts(value: Value) -> frozenset[str]:
    """Every concept key the value reads, including in member aggregates."""
    return frozenset(_value_concepts(value))


def _value_concepts(value: Value) -> Iterator[str]:
    match value:
        case Reading(concept):
            yield concept
        case Number() | Overlap():
            return
        case Arithmetic(_, left, right):
            yield from _value_concepts(left)
            yield from _value_concepts(right)
        case Call(_, arguments):
            for argument in arguments:
                yield from _value_concepts(argument)
        case Members(_, where, of):
            if where is not None:
                yield from concepts_read(where)
            if of is not None:
                yield from _value_concepts(of)
        case _:
            assert_never(value)


def household_terms(predicate: Predicate) -> Iterator[HouseholdWave]:
    """Every household wave the predicate's `moved` and `resident_overlap` name, depth first and into quantifier bodies
    but not into member aggregates (docs/design/phase6.md §2.1)."""
    for condition in conditions(predicate):
        match condition:
            case Moved(first, second):
                yield first
                yield second
            case Compare(left, _, right):
                yield from value_household_terms(left)
                yield from value_household_terms(right)
            case InStates() | InRange() | IsMissing():
                pass
            case _:
                assert_never(condition)


def value_household_terms(value: Value) -> Iterator[HouseholdWave]:
    """Every household wave the value's `resident_overlap` calls name, not into member aggregates."""
    match value:
        case Overlap(first, second):
            yield first.at
            yield second.at
        case Reading() | Number() | Members():
            return
        case Arithmetic(_, left, right):
            yield from value_household_terms(left)
            yield from value_household_terms(right)
        case Call(_, arguments):
            for argument in arguments:
                yield from value_household_terms(argument)
        case _:
            assert_never(value)
