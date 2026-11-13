"""Reference evaluator: the three-valued meaning of a predicate for one person, which the SQL compiler must match."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import assert_never

from .predicates import And, FixedWave, InRange, InStates, IsMissing, Predicate, ViewWave, WaveRef


class Truth(StrEnum):
    TRUE = 'true'
    FALSE = 'false'
    UNKNOWN = 'unknown'


@dataclass(frozen=True)
class Missing:
    reason: str


type Value = str | float | Missing
"""An observed state key (category), an observed number (number, money), or a missing value."""


def evaluate(predicate: Predicate, view_wave: int, values: Mapping[tuple[str, int], Value]) -> Truth:
    """Evaluate against one person's values keyed by `(concept, wave)`; only `Truth.TRUE` selects the person.

    Every `(concept, wave)` the predicate reads must be supplied; a value of the wrong kind raises `TypeError`.
    """
    match predicate:
        case And(children):
            results = [evaluate(child, view_wave, values) for child in children]
            if Truth.FALSE in results:
                return Truth.FALSE
            if Truth.UNKNOWN in results:
                return Truth.UNKNOWN
            return Truth.TRUE
        case InStates(concept, states, at):
            value = values[(concept, _wave(at, view_wave))]
            if isinstance(value, Missing):
                return Truth.UNKNOWN
            if not isinstance(value, str):
                raise TypeError(f'{concept} needs a state key, got {value!r}')
            return _truth(value in states)
        case InRange(concept, minimum, maximum, upper_inclusive, at):
            value = values[(concept, _wave(at, view_wave))]
            if isinstance(value, Missing):
                return Truth.UNKNOWN
            if isinstance(value, str):
                raise TypeError(f'{concept} needs a number, got {value!r}')
            above = minimum is None or value >= minimum
            below = maximum is None or (value <= maximum if upper_inclusive else value < maximum)
            return _truth(above and below)
        case IsMissing(concept, reasons, at):
            value = values[(concept, _wave(at, view_wave))]
            return _truth(isinstance(value, Missing) and (not reasons or value.reason in reasons))
        case _:
            assert_never(predicate)


def _wave(at: WaveRef, view_wave: int) -> int:
    match at:
        case ViewWave():
            return view_wave
        case FixedWave(number):
            return number
        case _:
            assert_never(at)


def _truth(condition: bool) -> Truth:
    return Truth.TRUE if condition else Truth.FALSE
