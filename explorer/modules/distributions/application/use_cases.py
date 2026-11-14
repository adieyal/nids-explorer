from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from functools import reduce

from explorer.modules.concepts import (
    DERIVED_GROUP,
    ConceptInvalid,
    ConceptNotFound,
    Entity,
    Kind,
    Tally,
    ValuePlan,
    WeightKind,
    WeightPlan,
)
from explorer.modules.rules import And

from ..domain import charts
from ..domain.coverage import WaveCoverage, wave_coverage
from ..domain.states import StateCounts, StateRow, WaveStateCount
from ..domain.statistics import CategoryShare, SamplePosition, category_shares, numeric_position, same_percent
from ..domain.weighting import Weighting
from .errors import InvalidStateRequest, WeightsUnavailable
from .ports import ConceptPlans, GroupCounts, StatePeople, ValueCounts, WeightedGroup, WeightedTally

MAX_STATE_CONCEPTS = 16
NO_UNITS = Tally(0, 0.0)


def weight_plan(concepts: ConceptPlans, kind: WeightKind, wave: int) -> WeightPlan:
    """The weight to read for a single-wave view of `wave`: the cross-sectional weight of that wave (ADR 0020). Raises
    `WeightsUnavailable` for a panel weight, which does not apply to one wave."""
    if kind is WeightKind.PANEL:
        raise WeightsUnavailable(kind, wave)
    return concepts.weight_plan(kind, wave)


def sample_position(
    counter: ValueCounts,
    plan: ValuePlan,
    current: int | None,
    persons: frozenset[int] | None,
    weight: WeightPlan | None = None,
) -> SamplePosition:
    if weight is None:
        counts = counter.counts(plan, persons, current)
        record, groups = counts.current, {item.group: _tallied(item) for item in counts.groups}
        weighting = None
    else:
        found = counter.weighted_counts(plan, persons, current, weight)
        record, groups = found.current, {item.group: item for item in found.groups}
        weighting = _covering(
            weight,
            (tally for item in found.groups for tally in (*item.values.values(), *item.states.values(), item.unusable)),
            found.uncovered,
        )
    source = record.source if record is not None else (plan.sources[0] if plan.sources else None)
    name = DERIVED_GROUP if source is None else source.group
    group = groups.get(name, WeightedGroup(name, {}, NO_UNITS))
    usable = record if record is not None and record.missing_reason is None else None
    value = usable.value if usable is not None else None
    held = (*group.values.values(), *group.states.values(), group.unusable)
    total = _sum(held)
    n = total.n if weighting is not None else None
    unusable = round(group.unusable.weight)
    if plan.kind is Kind.CATEGORY:
        if plan.derivation is not None or plan.relation is not None:  # no source codes: count by state
            state = usable.state if usable is not None else None
            shares, same = _shares(group.states, state, weighting)
        else:
            shares, same = _shares(group.values, value, weighting)
        return SamplePosition(source, record, round(total.weight), unusable, None, shares, same, n, weighting)
    weights = {key: tally.weight for key, tally in group.values.items()}
    return SamplePosition(
        source, record, round(total.weight), unusable, numeric_position(weights, value), (), None, n, weighting
    )


def _shares[Key: (float, str)](
    tallies: Mapping[Key, Tally], current: Key | None, weighting: Weighting | None
) -> tuple[tuple[CategoryShare, ...], float | None]:
    weights = {key: tally.weight for key, tally in tallies.items()}
    units = {key: tally.n for key, tally in tallies.items()} if weighting is not None else None
    return category_shares(weights, current, units), same_percent(weights, current)


def _tallied(group: GroupCounts) -> WeightedGroup:
    """Counted units as tallies, each with the weight of one per unit."""
    return WeightedGroup(
        group.group,
        {value: Tally(count, float(count)) for value, count in group.values.items()},
        Tally(group.unusable, float(group.unusable)),
        {state: Tally(count, float(count)) for state, count in group.states.items()},
    )


def _sum(tallies: Iterable[Tally]) -> Tally:
    return reduce(lambda first, second: Tally(first.n + second.n, first.weight + second.weight), tallies, NO_UNITS)


def _weighting(weight: WeightPlan, found: WeightedTally) -> Weighting:
    return _covering(weight, found.tallies.values(), found.uncovered)


def _covering(weight: WeightPlan, tallies: Iterable[Tally], uncovered: int) -> Weighting:
    covered = _sum(tallies)
    return Weighting(weight.kind, weight.value.concept, weight.wave, covered.n, uncovered, round(covered.weight))


def coverage(concepts: ConceptPlans, counter: ValueCounts, key: str) -> tuple[WaveCoverage, ...]:
    concept = concepts.get_concept(key)
    return tuple(
        wave_coverage(concept, wave, counter.outcomes(concepts.plan(key, wave))) for wave in concepts.bound_waves(key)
    )


def distribution(
    concepts: ConceptPlans,
    counter: ValueCounts,
    key: str,
    wave: int,
    persons: frozenset[int] | None,
    current: And | None,
    weight: WeightKind | None = None,
) -> charts.Distribution:
    concept = concepts.get_concept(key)
    unit = charts.chart_unit(concept)
    plans = (concepts.plan(key, wave),)
    if weight is None:
        counts = counter.tally(plans, wave, persons, unit)
        return charts.distribution(concept, unit, {readings[0]: count for readings, count in counts.items()}, current)
    chosen = weight_plan(concepts, weight, wave)
    found = counter.weighted_tally(plans, wave, persons, unit, chosen)
    tallies = {readings[0]: tally for readings, tally in found.tallies.items()}
    return charts.weighted_distribution(concept, unit, tallies, _weighting(chosen, found), current)


def crosstab(
    concepts: ConceptPlans,
    counter: ValueCounts,
    key: str,
    by: str,
    wave: int,
    persons: frozenset[int] | None,
    current: And | None,
    weight: WeightKind | None = None,
) -> charts.Crosstab:
    concept, other = concepts.get_concept(key), concepts.get_concept(by)
    unit = charts.chart_unit(concept, other)
    plans = (concepts.plan(key, wave), concepts.plan(by, wave))
    if weight is None:
        counts = counter.tally(plans, wave, persons, unit)
        pairs = {(readings[0], readings[1]): count for readings, count in counts.items()}
        return charts.crosstab(concept, other, unit, pairs, current)
    chosen = weight_plan(concepts, weight, wave)
    found = counter.weighted_tally(plans, wave, persons, unit, chosen)
    tallies = {(readings[0], readings[1]): tally for readings, tally in found.tallies.items()}
    return charts.weighted_crosstab(concept, other, unit, tallies, _weighting(chosen, found), current)


def compare_distribution(
    concepts: ConceptPlans,
    counter: ValueCounts,
    key: str,
    wave: int,
    persons_a: frozenset[int] | None,
    persons_b: frozenset[int],
    current: And | None,
    weight: WeightKind | None = None,
) -> charts.Comparison:
    """Each side counted with the port; the axis comes from both sides' counts merged."""
    concept = concepts.get_concept(key)
    unit = charts.chart_unit(concept)
    plans = (concepts.plan(key, wave),)
    if weight is None:
        sides = tuple(
            {readings[0]: count for readings, count in counter.tally(plans, wave, persons, unit).items()}
            for persons in (persons_a, persons_b)
        )
        return charts.compare_distribution(concept, unit, sides[0], sides[1], current)
    plan = weight_plan(concepts, weight, wave)
    found = tuple(counter.weighted_tally(plans, wave, persons, unit, plan) for persons in (persons_a, persons_b))
    tallies = tuple({readings[0]: tally for readings, tally in side.tallies.items()} for side in found)
    weightings = tuple(_weighting(plan, side) for side in found)
    return charts.weighted_compare_distribution(
        concept, unit, tallies[0], tallies[1], weightings[0], weightings[1], current
    )


def compare_crosstab(
    concepts: ConceptPlans,
    counter: ValueCounts,
    key: str,
    by: str,
    wave: int,
    persons_a: frozenset[int] | None,
    persons_b: frozenset[int],
    current: And | None,
    weight: WeightKind | None = None,
) -> charts.CrosstabComparison:
    concept, other = concepts.get_concept(key), concepts.get_concept(by)
    unit = charts.chart_unit(concept, other)
    plans = (concepts.plan(key, wave), concepts.plan(by, wave))
    if weight is None:
        sides = tuple(
            {(readings[0], readings[1]): count for readings, count in counter.tally(plans, wave, persons, unit).items()}
            for persons in (persons_a, persons_b)
        )
        return charts.compare_crosstab(concept, other, unit, sides[0], sides[1], current)
    plan = weight_plan(concepts, weight, wave)
    found = tuple(counter.weighted_tally(plans, wave, persons, unit, plan) for persons in (persons_a, persons_b))
    tallies = tuple({(readings[0], readings[1]): tally for readings, tally in side.tallies.items()} for side in found)
    weightings = tuple(_weighting(plan, side) for side in found)
    return charts.weighted_compare_crosstab(
        concept, other, unit, tallies[0], tallies[1], weightings[0], weightings[1], current
    )


def state_counts(
    concepts: ConceptPlans,
    people: Callable[[str, int], StatePeople],
    keys: tuple[str, ...],
    state: str,
    persons: frozenset[int] | None,
) -> StateCounts:
    """For each concept and each wave it is collected in, how many of `persons` (everyone if None) are in `state` and
    how many have any state. Raises `InvalidStateRequest` unless there are 1 to 16 keys, each a person category concept
    with that state."""
    if not 1 <= len(keys) <= MAX_STATE_CONCEPTS:
        raise InvalidStateRequest(f'Choose from 1 to {MAX_STATE_CONCEPTS} concepts.')
    for key in keys:
        _check_countable(concepts, key, state)
    rows = []
    for key in keys:
        waves = []
        for wave in concepts.bound_waves(key):
            found = people(key, wave)
            in_state = found.states.get(state, frozenset())
            if persons is None:
                waves.append(WaveStateCount(wave, len(in_state), len(found.observed)))
            else:
                waves.append(WaveStateCount(wave, len(in_state & persons), len(found.observed & persons)))
        rows.append(StateRow(key, tuple(waves)))
    return StateCounts(state, tuple(rows))


def _check_countable(concepts: ConceptPlans, key: str, state: str) -> None:
    try:
        concept = concepts.get_concept(key)
    except ConceptNotFound:
        raise InvalidStateRequest(f'No concept is called {key!r}.') from None
    except ConceptInvalid as error:
        raise InvalidStateRequest(str(error)) from None
    if concept.kind is not Kind.CATEGORY or concept.entity is not Entity.PERSON:
        raise InvalidStateRequest(f'{key} is not a person category concept.')
    if state not in {entry.key for entry in concept.states}:
        raise InvalidStateRequest(f'{key} has no state {state!r}.')
