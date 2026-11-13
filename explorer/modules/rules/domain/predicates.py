"""Predicate tree for selecting people by concept values (docs/adr/0004-predicates-three-valued-logic.md)."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from typing import assert_never

WAVES = range(1, 5)


@dataclass(frozen=True)
class ViewWave:
    """The wave being viewed, resolved when the predicate is evaluated."""


@dataclass(frozen=True)
class FixedWave:
    number: int


type WaveRef = ViewWave | FixedWave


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


@dataclass(frozen=True)
class InRange:
    """A number or money concept's value lies between the bounds; the lower bound is inclusive, `None` is open."""

    concept: str
    minimum: float | None
    maximum: float | None
    upper_inclusive: bool
    at: WaveRef


@dataclass(frozen=True)
class IsMissing:
    """The concept's value is missing for one of `reasons`; no reasons means any reason."""

    concept: str
    reasons: tuple[str, ...]
    at: WaveRef


type Condition = InStates | InRange | IsMissing
type Predicate = And | Or | Not | Condition


def wave_number(at: WaveRef, view_wave: int) -> int:
    """The wave a condition reads, with the view wave resolved to `view_wave`."""
    match at:
        case ViewWave():
            return view_wave
        case FixedWave(number):
            return number
        case _:
            assert_never(at)


def conditions(predicate: Predicate) -> Iterator[Condition]:
    """Every condition in the predicate, depth first, repeats included."""
    match predicate:
        case And(children) | Or(children):
            for child in children:
                yield from conditions(child)
        case Not(child):
            yield from conditions(child)
        case InStates() | InRange() | IsMissing():
            yield predicate
        case _:
            assert_never(predicate)


def readings(predicate: Predicate, view_wave: int) -> frozenset[tuple[str, int]]:
    """Every `(concept, wave)` the predicate reads when `view_wave` is viewed."""
    return frozenset((condition.concept, wave_number(condition.at, view_wave)) for condition in conditions(predicate))
