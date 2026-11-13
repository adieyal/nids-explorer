from __future__ import annotations

from dataclasses import dataclass

from explorer.modules.concepts import MissingReason, ValuePlan

DEATH_CONCEPT = 'interview_outcome'
DEATH_STATES = frozenset({'household_deceased', 'deceased_this_wave', 'deceased_prior_wave'})
WAVES = (1, 2, 3, 4)
MAX_VALUE_STATES = 8


class InvalidTrajectory(ValueError):
    """A trajectory request the concept cannot answer: binning a category, fixed bins without buckets or with too
    many, or an unknown wave or state key."""


@dataclass(frozen=True)
class Observation:
    """What the adapter saw for one person in one wave, before any state is assigned.

    `evidence`: the person has a `person_wave` row in the wave. `deceased`: the wave's death plan reads one of the
    plan's death states. Exactly one of `state`, `bin`, `value`, `missing` is set: a category's state, a binned
    number's bin index (how many edges are <= the value), an unbinned number's value, or the missing reason
    (`NO_RECORD` when the person, or for a household concept their `person_wave` household, has no row in the
    concept relation; `NOT_COLLECTED` when the wave's plan has no sources)."""

    evidence: bool
    deceased: bool
    state: str | None = None
    bin: int | None = None
    value: float | None = None
    missing: MissingReason | None = None


@dataclass(frozen=True)
class WavePlan:
    wave: int
    value: ValuePlan  # the concept in this wave (no sources: not collected)
    death: ValuePlan  # DEATH_CONCEPT in this wave
    edges: tuple[float, ...] | None  # numbers only: ascending lower bin edges; None reads raw values


@dataclass(frozen=True)
class TrajectoryPlan:
    concept: str
    waves: tuple[WavePlan, ...]  # one per wave in WAVES, in order
    death_states: frozenset[str]


@dataclass(frozen=True)
class Cohort:
    """The people followed: those with a `person_wave` row in `baseline_wave`, restricted to `persons`.
    `baseline_wave` None drops the evidence requirement (the timeline's cohort of one); then `persons` is required."""

    baseline_wave: int | None
    persons: frozenset[int] | None


@dataclass(frozen=True)
class WaveCondition:
    """People whose observation in `wave` matches: each field None means any. `readings` holds `('state', key)`,
    `('bin', index)` or `('missing', reason)` pairs; a match needs one of them."""

    wave: int
    evidence: bool | None
    deceased: bool | None
    readings: frozenset[tuple[str, str | int]] | None


@dataclass(frozen=True)
class Selection:
    conditions: tuple[WaveCondition, ...]  # ANDed; empty selects the whole cohort
    pid: int | None = None  # restricts to one person when set
