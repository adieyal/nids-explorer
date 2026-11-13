"""One person followed across the waves for many concepts: a cohort of one (ADR 0007)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

from .observations import WAVES, Observation

TIMELINE_HEADER = ('interview_outcome', 'age')

type Status = Literal['observed', 'deceased', 'no_evidence']


@dataclass(frozen=True)
class WaveStatus:
    wave: int
    status: Status
    hhid: int | None  # the person's person_wave household in the wave


@dataclass(frozen=True)
class TimelineRow:
    concept: str
    # Per wave; None where the wave status is not 'observed'. The row's cells are None when the concept no longer
    # exists.
    cells: tuple[Observation | None, ...] | None


@dataclass(frozen=True)
class PersonTimeline:
    pid: int
    waves: tuple[WaveStatus, ...]
    rows: tuple[TimelineRow, ...]


def timeline_keys(domain_keys: Sequence[str]) -> tuple[str, ...]:
    """`TIMELINE_HEADER`, then the domain's concepts, each concept at its first occurrence only."""
    return tuple(dict.fromkeys((*TIMELINE_HEADER, *domain_keys)))


def person_timeline(
    pid: int,
    keys: Sequence[str],
    evidence: Sequence[bool],
    households: Sequence[int | None],
    observations: Mapping[str, tuple[Observation, ...]],
) -> PersonTimeline:
    """The timeline rows for `keys`, from the person's evidence and household per wave and their observations of each
    concept that still exists (keys missing from `observations` were removed). A wave is deceased when the death plan
    reads a death state, by the same precedence as trajectories: no evidence first."""
    statuses: list[WaveStatus] = []
    for position, wave in enumerate(WAVES):
        deceased = any(observed[position].deceased for observed in observations.values())
        status: Status = 'no_evidence' if not evidence[position] else 'deceased' if deceased else 'observed'
        statuses.append(WaveStatus(wave, status, households[position]))
    rows = tuple(
        TimelineRow(
            key,
            None
            if key not in observations
            else tuple(
                observation if wave.status == 'observed' else None
                for observation, wave in zip(observations[key], statuses, strict=True)
            ),
        )
        for key in keys
    )
    return PersonTimeline(pid, tuple(statuses), rows)
