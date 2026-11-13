from __future__ import annotations

from dataclasses import dataclass

from ..domain.observations import Observation


@dataclass(frozen=True)
class MemberPage:
    total: int
    members: tuple[tuple[int, tuple[Observation, ...]], ...]  # (pid, one observation per wave), ascending pid


@dataclass(frozen=True)
class PersonMarks:
    evidence: tuple[bool, ...]  # per wave
    households: tuple[int | None, ...]  # per wave, person_wave.hhid
    observations: tuple[tuple[Observation, ...], ...]  # per plan, per wave
