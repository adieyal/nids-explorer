"""State counts: how many people hold one state of several category concepts, wave by wave."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WaveStateCount:
    """`count` people in the state among the `observed` people who have any state in `wave`."""

    wave: int
    count: int
    observed: int


@dataclass(frozen=True)
class StateRow:
    """One concept's counts in each wave it is collected in, ascending."""

    concept: str
    waves: tuple[WaveStateCount, ...]


@dataclass(frozen=True)
class StateCounts:
    state: str
    rows: tuple[StateRow, ...]
