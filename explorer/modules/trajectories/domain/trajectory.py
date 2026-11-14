"""A cohort's trajectory: raw observation paths folded into state paths, and the counts, matrices and flows computed
from them (ADR 0006)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace

from explorer.modules.concepts import MissingReason, Tally

from .binning import Binning
from .observations import WAVES, Cohort, InvalidTrajectory, Observation
from .states import StateKind, StateSpace
from .weighting import Weighting


@dataclass(frozen=True)
class WaveCounts:
    wave: int
    counts: tuple[int, ...]  # per state index; sums to the cohort size
    missing: Mapping[MissingReason, int]  # the *missing state broken down, in MissingReason order, reasons that occur
    # Weighted trajectories only (None otherwise): `counts` and `missing` then hold weight sums rounded once, and these
    # hold the unweighted people behind them.
    n: tuple[int, ...] | None = None
    missing_n: Mapping[MissingReason, int] | None = None


@dataclass(frozen=True)
class Trajectory:
    concept: str
    binning: Binning | None
    baseline_wave: int
    size: int
    space: StateSpace
    waves: tuple[WaveCounts, ...]  # WAVES order
    paths: Mapping[tuple[int, ...], int]  # state index per wave → people; largest first, ties in path order
    # Weighted trajectories only (None otherwise): the covered people's state paths with their unrounded weight sums,
    # heaviest first. `size` and `paths` still count everyone in the cohort, so the dots and the state space don't
    # change.
    tallies: Mapping[tuple[int, ...], Tally] | None = None
    weighting: Weighting | None = None


@dataclass(frozen=True)
class TransitionMatrix:
    from_wave: int
    to_wave: int
    counts: tuple[tuple[int, ...], ...]  # [from state][to state]; rounded weight sums when weighted
    row_percent: tuple[tuple[float | None, ...], ...]  # of the row total; None for an empty row
    n: tuple[tuple[int, ...], ...] | None = None  # weighted only: the people behind each cell


@dataclass(frozen=True)
class Flow:
    from_wave: int  # to the next wave
    source: int
    target: int
    count: int  # a rounded weight sum when weighted
    n: int | None = None  # weighted only: the people behind it


def trajectory(
    concept: str,
    binning: Binning | None,
    cohort: Cohort,
    space: StateSpace,
    paths: Mapping[tuple[Observation, ...], int],
    weighted: Mapping[tuple[Observation, ...], Tally] | None = None,
    weighting: Weighting | None = None,
) -> Trajectory:
    """Folds raw observation paths (one observation per wave, with how many cohort members share them) into state
    paths. `weighted` holds the covered people's paths with their `Tally`, and `weighting` says how they were
    weighted: both or neither."""
    if cohort.baseline_wave is None:
        raise ValueError('a trajectory follows a cohort from its baseline wave')
    if (weighted is None) != (weighting is None):
        raise ValueError('a weighted trajectory needs both the weighted paths and the weighting')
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
    built = Trajectory(concept, binning, cohort.baseline_wave, sum(folded.values()), space, waves, ordered)
    if weighted is None:
        return built
    waves, tallies = _weigh(space, missing_index, weighted)
    return replace(built, waves=waves, tallies=tallies, weighting=weighting)


def _weigh(
    space: StateSpace, missing_index: int, weighted: Mapping[tuple[Observation, ...], Tally]
) -> tuple[tuple[WaveCounts, ...], dict[tuple[int, ...], Tally]]:
    """The weighted `waves` and `tallies` of a trajectory: weight sums over the folded paths, rounded once per cell."""
    states: dict[Observation, int] = {}
    size = len(space.states)
    weights = [[0.0] * size for _ in WAVES]
    people = [[0] * size for _ in WAVES]
    missing_weight: list[dict[MissingReason, float]] = [{} for _ in WAVES]
    missing_people: list[dict[MissingReason, int]] = [{} for _ in WAVES]
    folded: dict[tuple[int, ...], Tally] = {}
    for observations, tally in weighted.items():
        if len(observations) != len(WAVES):
            raise ValueError(f'a path needs one observation per wave, not {len(observations)}')
        path: list[int] = []
        for position, observation in enumerate(observations):
            index = states.get(observation)
            if index is None:
                index = states[observation] = space.index(observation)
            path.append(index)
            weights[position][index] += tally.weight
            people[position][index] += tally.n
            if index == missing_index and observation.missing is not None:
                reason = observation.missing
                missing_weight[position][reason] = missing_weight[position].get(reason, 0.0) + tally.weight
                missing_people[position][reason] = missing_people[position].get(reason, 0) + tally.n
        key = tuple(path)
        before = folded.get(key)
        folded[key] = tally if before is None else Tally(before.n + tally.n, before.weight + tally.weight)
    waves = tuple(
        WaveCounts(
            wave,
            tuple(round(weight) for weight in weights[position]),
            {
                reason: round(missing_weight[position][reason])
                for reason in MissingReason
                if reason in missing_weight[position]
            },
            tuple(people[position]),
            {
                reason: missing_people[position][reason]
                for reason in MissingReason
                if reason in missing_people[position]
            },
        )
        for position, wave in enumerate(WAVES)
    )
    ordered = dict(sorted(folded.items(), key=lambda item: (-item[1].weight, item[0])))
    return waves, ordered


def matrix(trajectory: Trajectory, from_wave: int, to_wave: int) -> TransitionMatrix:
    """How many people moved from each state in `from_wave` to each state in `to_wave`, any later wave."""
    if from_wave not in WAVES or to_wave not in WAVES or from_wave >= to_wave:
        raise InvalidTrajectory(f'Choose two waves from {WAVES[0]} to {WAVES[-1]}, the first earlier than the second.')
    size = len(trajectory.space.states)
    first, last = WAVES.index(from_wave), WAVES.index(to_wave)
    if trajectory.tallies is not None:
        grid = [[0.0] * size for _ in range(size)]
        people = [[0] * size for _ in range(size)]
        for path, tally in trajectory.tallies.items():
            grid[path[first]][path[last]] += tally.weight
            people[path[first]][path[last]] += tally.n
        percents = tuple(tuple(100 * cell / sum(row) if sum(row) else None for cell in row) for row in grid)
        rounded = tuple(tuple(round(cell) for cell in row) for row in grid)
        return TransitionMatrix(from_wave, to_wave, rounded, percents, tuple(map(tuple, people)))
    counts = [[0] * size for _ in range(size)]
    for path, count in trajectory.paths.items():
        counts[path[first]][path[last]] += count
    percents = tuple(tuple(100 * count / sum(row) if sum(row) else None for count in row) for row in counts)
    return TransitionMatrix(from_wave, to_wave, tuple(map(tuple, counts)), percents)


def flows(trajectory: Trajectory) -> tuple[Flow, ...]:
    """The non-zero flows between each pair of adjacent waves, by wave, source and target."""
    if trajectory.tallies is not None:
        return _weighted_flows(trajectory.tallies)
    tally: dict[tuple[int, int, int], int] = {}
    for path, count in trajectory.paths.items():
        for position in range(len(WAVES) - 1):
            key = (WAVES[position], path[position], path[position + 1])
            tally[key] = tally.get(key, 0) + count
    return tuple(Flow(wave, source, target, count) for (wave, source, target), count in sorted(tally.items()) if count)


def _weighted_flows(tallies: Mapping[tuple[int, ...], Tally]) -> tuple[Flow, ...]:
    """The flows over the covered people: weight sums rounded once per flow, the people behind each beside it. A flow of
    people whose weights round to zero stays."""
    weights: dict[tuple[int, int, int], float] = {}
    people: dict[tuple[int, int, int], int] = {}
    for path, tally in tallies.items():
        for position in range(len(WAVES) - 1):
            key = (WAVES[position], path[position], path[position + 1])
            weights[key] = weights.get(key, 0.0) + tally.weight
            people[key] = people.get(key, 0) + tally.n
    return tuple(
        Flow(wave, source, target, round(weights[wave, source, target]), people[wave, source, target])
        for wave, source, target in sorted(weights)
        if people[wave, source, target]
    )
