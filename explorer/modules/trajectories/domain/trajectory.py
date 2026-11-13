"""A cohort's trajectory: raw observation paths folded into state paths, and the counts, matrices and flows computed
from them (ADR 0006)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from explorer.modules.concepts import MissingReason

from .binning import Binning
from .observations import WAVES, Cohort, InvalidTrajectory, Observation
from .states import StateKind, StateSpace


@dataclass(frozen=True)
class WaveCounts:
    wave: int
    counts: tuple[int, ...]  # per state index; sums to the cohort size
    missing: Mapping[MissingReason, int]  # the *missing state broken down, in MissingReason order, reasons that occur


@dataclass(frozen=True)
class Trajectory:
    concept: str
    binning: Binning | None
    baseline_wave: int
    size: int
    space: StateSpace
    waves: tuple[WaveCounts, ...]  # WAVES order
    paths: Mapping[tuple[int, ...], int]  # state index per wave → people; largest first, ties in path order


@dataclass(frozen=True)
class TransitionMatrix:
    from_wave: int
    to_wave: int
    counts: tuple[tuple[int, ...], ...]  # [from state][to state]
    row_percent: tuple[tuple[float | None, ...], ...]  # of the row total; None for an empty row


@dataclass(frozen=True)
class Flow:
    from_wave: int  # to the next wave
    source: int
    target: int
    count: int


def trajectory(
    concept: str,
    binning: Binning | None,
    cohort: Cohort,
    space: StateSpace,
    paths: Mapping[tuple[Observation, ...], int],
) -> Trajectory:
    """Folds raw observation paths (one observation per wave, with how many cohort members share them) into state
    paths."""
    if cohort.baseline_wave is None:
        raise ValueError('a trajectory follows a cohort from its baseline wave')
    missing_index = next(index for index, state in enumerate(space.states) if state.kind is StateKind.MISSING)
    states: dict[Observation, int] = {}
    counts = [[0] * len(space.states) for _ in WAVES]
    missing: list[dict[MissingReason, int]] = [{} for _ in WAVES]
    folded: dict[tuple[int, ...], int] = {}
    for observations, count in paths.items():
        if len(observations) != len(WAVES):
            raise ValueError(f'a path needs one observation per wave, not {len(observations)}')
        path: list[int] = []
        for position, observation in enumerate(observations):
            index = states.get(observation)
            if index is None:
                index = states[observation] = space.index(observation)
            path.append(index)
            counts[position][index] += count
            if index == missing_index and observation.missing is not None:
                reasons = missing[position]
                reasons[observation.missing] = reasons.get(observation.missing, 0) + count
        key = tuple(path)
        folded[key] = folded.get(key, 0) + count
    waves = tuple(
        WaveCounts(
            wave,
            tuple(counts[position]),
            {reason: missing[position][reason] for reason in MissingReason if reason in missing[position]},
        )
        for position, wave in enumerate(WAVES)
    )
    ordered = dict(sorted(folded.items(), key=lambda item: (-item[1], item[0])))
    return Trajectory(concept, binning, cohort.baseline_wave, sum(folded.values()), space, waves, ordered)


def matrix(trajectory: Trajectory, from_wave: int, to_wave: int) -> TransitionMatrix:
    """How many people moved from each state in `from_wave` to each state in `to_wave`, any later wave."""
    if from_wave not in WAVES or to_wave not in WAVES or from_wave >= to_wave:
        raise InvalidTrajectory(f'Choose two waves from {WAVES[0]} to {WAVES[-1]}, the first earlier than the second.')
    size = len(trajectory.space.states)
    first, last = WAVES.index(from_wave), WAVES.index(to_wave)
    grid = [[0] * size for _ in range(size)]
    for path, count in trajectory.paths.items():
        grid[path[first]][path[last]] += count
    percents = tuple(tuple(100 * count / sum(row) if sum(row) else None for count in row) for row in grid)
    return TransitionMatrix(from_wave, to_wave, tuple(map(tuple, grid)), percents)


def flows(trajectory: Trajectory) -> tuple[Flow, ...]:
    """The non-zero flows between each pair of adjacent waves, by wave, source and target."""
    tally: dict[tuple[int, int, int], int] = {}
    for path, count in trajectory.paths.items():
        for position in range(len(WAVES) - 1):
            key = (WAVES[position], path[position], path[position + 1])
            tally[key] = tally.get(key, 0) + count
    return tuple(Flow(wave, source, target, count) for (wave, source, target), count in sorted(tally.items()) if count)
