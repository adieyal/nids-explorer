from __future__ import annotations

from dataclasses import dataclass

from ..domain.relatives import Coresidence, CoresidenceMissing, Relative


@dataclass(frozen=True)
class RelativeEntry:
    """One linked relative in a wave. `pid` is set only when the relative has a person page; `status` is None
    exactly when `missing` says why."""

    relation: Relative
    pid: int | None
    hhid: int | None
    status: Coresidence | None
    missing: CoresidenceMissing | None
    source: str


@dataclass(frozen=True)
class WaveRelatives:
    wave: int
    hhid: int | None  # the person's resident household
    relatives: tuple[RelativeEntry, ...]


@dataclass(frozen=True)
class PersonRelatives:
    pid: int
    waves: tuple[WaveRelatives, ...]
