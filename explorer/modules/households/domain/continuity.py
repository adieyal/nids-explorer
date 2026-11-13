from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Link:
    from_wave: int
    from_hhid: int
    to_wave: int
    to_hhid: int
    shared: int  # resident overlap, household_transitions


@dataclass(frozen=True)
class Frame:
    wave: int
    hhid: int | None  # None: the main line does not reach this wave
    shared: int | None  # residents shared with the previous frame towards the anchor; None for the anchor
