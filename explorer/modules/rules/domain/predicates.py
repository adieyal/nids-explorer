"""Predicate tree for selecting people by concept values (docs/adr/0004-predicates-three-valued-logic.md)."""

from __future__ import annotations

from dataclasses import dataclass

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


type Predicate = And | InStates | InRange | IsMissing
