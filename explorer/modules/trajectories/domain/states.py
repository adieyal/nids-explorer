"""The states of a trajectory and the precedence rule that assigns one to each observation (ADR 0005).

First match wins: no evidence, deceased, missing (any reason), else the concept's state or bin. A category with more
than `MAX_VALUE_STATES` held states keeps its most frequent ones and folds the rest into `*other`.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from explorer.modules.concepts import Concept, Kind, MissingReason
from explorer.modules.distributions import bucket_label

from .binning import QUANTILE_GROUPS, Binning
from .observations import MAX_VALUE_STATES, WAVES, InvalidTrajectory, Observation, WaveCondition

OTHER = '*other'
MISSING = '*missing'
DECEASED = '*deceased'
NO_EVIDENCE = '*no_evidence'
OTHER_LABEL = 'Other'

type ReadingKey = tuple[str, str | int]  # ('state', key), ('bin', index) or ('missing', reason)
type Bounds = tuple[float | None, float | None]


class StateKind(StrEnum):
    VALUE = 'value'
    OTHER = 'other'
    MISSING = 'missing'
    DECEASED = 'deceased'
    NO_EVIDENCE = 'no_evidence'


@dataclass(frozen=True)
class TrajectoryState:
    key: str
    label: str | None  # None for MISSING, DECEASED and NO_EVIDENCE, whose labels are in the catalogue
    kind: StateKind
    members: tuple[str, ...] = ()  # OTHER: the folded state keys, in concept order
    bounds: tuple[Bounds | None, ...] = ()  # binned VALUE: [low, high) per wave, None for an empty group; () otherwise


@dataclass(frozen=True)
class StateSpace:
    """Value states (concept order, or ascending bins), then `*other` if any state is folded, then `*missing`,
    `*deceased` and `*no_evidence`, always in that order and always present.

    `readings` maps each value reading, `('state', key)` or `('bin', index)`, to the index of the value or `*other`
    state holding it; `edges` are the bin edges per wave the bin indexes refer to (empty for a category)."""

    states: tuple[TrajectoryState, ...]
    readings: Mapping[ReadingKey, int]
    edges: Mapping[int, tuple[float, ...]]

    def index(self, observation: Observation) -> int:
        return classify(self, observation)

    def condition(self, wave: int, key: str) -> WaveCondition:
        """The observations in `wave` that `index` puts in the state called `key`."""
        if wave not in WAVES:
            raise InvalidTrajectory(f'There is no wave {wave}; choose one of {", ".join(map(str, WAVES))}.')
        position = next((index for index, state in enumerate(self.states) if state.key == key), None)
        if position is None:
            raise InvalidTrajectory(f'This trajectory has no state {key!r}.')
        kind = self.states[position].kind
        if kind is StateKind.NO_EVIDENCE:
            return WaveCondition(wave, False, None, None)
        if kind is StateKind.DECEASED:
            return WaveCondition(wave, True, True, None)
        if kind is StateKind.MISSING:
            return WaveCondition(wave, True, False, frozenset(('missing', reason) for reason in MissingReason))
        held = frozenset(reading for reading, index in self.readings.items() if index == position)
        return WaveCondition(wave, True, False, held)


def classify(space: StateSpace, observation: Observation) -> int:
    """The index of the state an observation is in, by the precedence rule."""
    count = len(space.states)
    if not observation.evidence:
        return count - 1
    if observation.deceased:
        return count - 2
    if observation.missing is not None:
        return count - 3
    reading = value_reading(observation)
    if reading not in space.readings:
        raise ValueError(f'{observation!r} is in no state of this trajectory')
    return space.readings[reading]


def value_reading(observation: Observation) -> ReadingKey:
    if observation.state is not None:
        return ('state', observation.state)
    if observation.bin is not None:
        return ('bin', observation.bin)
    raise ValueError(f'{observation!r} holds neither a state nor a bin')


def state_space(
    concept: Concept,
    edges_by_wave: Mapping[int, tuple[float, ...]],
    binning: Binning | None,
    paths: Mapping[tuple[Observation, ...], int],
) -> StateSpace:
    """The states the raw `paths` (four observations each, with how many people share them) fall into."""
    held = Counter[ReadingKey]()
    for observations, count in paths.items():
        for observation in observations:
            if observation.evidence and not observation.deceased and observation.missing is None:
                held[value_reading(observation)] += count
    if concept.kind is Kind.CATEGORY:
        values, readings = _category_states(concept, held)
        edges: Mapping[int, tuple[float, ...]] = {}
    elif binning is None:
        raise ValueError(f'{concept.key} is a number and needs a binning')
    else:
        values, readings = _bin_states(concept, binning, edges_by_wave, held)
        edges = dict(edges_by_wave)
    special = (
        TrajectoryState(MISSING, None, StateKind.MISSING),
        TrajectoryState(DECEASED, None, StateKind.DECEASED),
        TrajectoryState(NO_EVIDENCE, None, StateKind.NO_EVIDENCE),
    )
    return StateSpace((*values, *special), readings, edges)


def _category_states(
    concept: Concept, held: Counter[ReadingKey]
) -> tuple[tuple[TrajectoryState, ...], dict[ReadingKey, int]]:
    known = {state.key for state in concept.states}
    unknown = sorted(str(key) for _, key in held if key not in known)
    if unknown:
        raise ValueError(f'{concept.key} has no states {", ".join(unknown)}')
    present = [state for state in concept.states if held[('state', state.key)]]
    kept = present
    if len(present) > MAX_VALUE_STATES:
        ranked = sorted(present, key=lambda state: held[('state', state.key)], reverse=True)  # stable: concept order
        chosen = set(ranked[: MAX_VALUE_STATES - 1])
        kept = [state for state in present if state in chosen]
    states = [TrajectoryState(state.key, state.label, StateKind.VALUE) for state in kept]
    readings: dict[ReadingKey, int] = {('state', state.key): index for index, state in enumerate(kept)}
    folded = [state for state in present if state not in kept]
    if folded:
        readings.update((('state', state.key), len(states)) for state in folded)
        states.append(
            TrajectoryState(OTHER, OTHER_LABEL, StateKind.OTHER, members=tuple(state.key for state in folded))
        )
    return tuple(states), readings


def _bin_states(
    concept: Concept,
    binning: Binning,
    edges_by_wave: Mapping[int, tuple[float, ...]],
    held: Counter[ReadingKey],
) -> tuple[tuple[TrajectoryState, ...], dict[ReadingKey, int]]:
    if binning is Binning.WAVE:
        groups = tuple(
            TrajectoryState(
                f'q{group}',
                _quantile_label(group),
                StateKind.VALUE,
                bounds=tuple(_group_bounds(edges_by_wave[wave], group) for wave in WAVES),
            )
            for group in range(1, QUANTILE_GROUPS + 1)
        )
        return groups, {('bin', group): group - 1 for group in range(1, QUANTILE_GROUPS + 1)}
    edges = edges_by_wave[WAVES[0]]
    whole = all(edge.is_integer() for edge in edges)
    states: list[TrajectoryState] = []
    readings: dict[ReadingKey, int] = {}
    for index in range(len(edges) + 1):
        if not held[('bin', index)]:
            continue
        low = edges[index - 1] if index else None
        high = edges[index] if index < len(edges) else None
        readings[('bin', index)] = len(states)
        states.append(
            TrajectoryState(
                _range_key(low, high),
                bucket_label(concept.kind, low, high, whole),
                StateKind.VALUE,
                bounds=((low, high),) * len(WAVES),
            )
        )
    return tuple(states), readings


def _group_bounds(edges: tuple[float, ...], group: int) -> Bounds | None:
    """Quantile group `group` (bin index, from 1) in one wave: None when it is empty because edges repeat or stop."""
    if group > len(edges):
        return None
    low = edges[group - 1]
    high = edges[group] if group < len(edges) else None
    return None if high == low else (low, high)


def _quantile_label(group: int) -> str:
    suffix = ' (lowest)' if group == 1 else ' (highest)' if group == QUANTILE_GROUPS else ''
    return f'Quintile {group}{suffix}'


def _range_key(low: float | None, high: float | None) -> str:
    """The bin as filter range text, as chart buckets are keyed: '0..<2000', '20000..', '..<0'."""
    lower = '' if low is None else _number(low)
    upper = '' if high is None else f'<{_number(high)}'
    return f'{lower}..{upper}'


def _number(value: float) -> str:
    return str(int(value)) if value.is_integer() else repr(value)
