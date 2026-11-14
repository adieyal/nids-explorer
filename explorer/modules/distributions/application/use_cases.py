from __future__ import annotations

from explorer.modules.concepts import DERIVED_GROUP, Kind, ValuePlan
from explorer.modules.rules import And

from ..domain import charts
from ..domain.coverage import WaveCoverage, wave_coverage
from ..domain.statistics import SamplePosition, category_shares, numeric_position, same_percent
from .ports import ConceptPlans, GroupCounts, ValueCounts


def sample_position(
    counter: ValueCounts, plan: ValuePlan, current: int | None, persons: frozenset[int] | None
) -> SamplePosition:
    counts = counter.counts(plan, persons, current)
    source = counts.current.source if counts.current is not None else (plan.sources[0] if plan.sources else None)
    name = DERIVED_GROUP if source is None else source.group
    group = next((item for item in counts.groups if item.group == name), GroupCounts(name, {}, 0))
    usable = counts.current if counts.current is not None and counts.current.missing_reason is None else None
    value = usable.value if usable is not None else None
    total = sum(group.values.values()) + sum(group.states.values()) + group.unusable
    if plan.kind is Kind.CATEGORY:
        if plan.derivation is not None:
            state = usable.state if usable is not None else None
            return SamplePosition(
                source,
                counts.current,
                total,
                group.unusable,
                None,
                category_shares(group.states, state),
                same_percent(group.states, state),
            )
        categories = category_shares(group.values, value)
        return SamplePosition(
            source, counts.current, total, group.unusable, None, categories, same_percent(group.values, value)
        )
    return SamplePosition(
        source, counts.current, total, group.unusable, numeric_position(group.values, value), (), None
    )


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
) -> charts.Distribution:
    concept = concepts.get_concept(key)
    unit = charts.chart_unit(concept)
    counts = counter.tally((concepts.plan(key, wave),), wave, persons, unit)
    return charts.distribution(concept, unit, {readings[0]: count for readings, count in counts.items()}, current)


def crosstab(
    concepts: ConceptPlans,
    counter: ValueCounts,
    key: str,
    by: str,
    wave: int,
    persons: frozenset[int] | None,
    current: And | None,
) -> charts.Crosstab:
    concept, other = concepts.get_concept(key), concepts.get_concept(by)
    unit = charts.chart_unit(concept, other)
    counts = counter.tally((concepts.plan(key, wave), concepts.plan(by, wave)), wave, persons, unit)
    pairs = {(readings[0], readings[1]): count for readings, count in counts.items()}
    return charts.crosstab(concept, other, unit, pairs, current)


def compare_distribution(
    concepts: ConceptPlans,
    counter: ValueCounts,
    key: str,
    wave: int,
    persons_a: frozenset[int] | None,
    persons_b: frozenset[int],
    current: And | None,
) -> charts.Comparison:
    """Each side counted with the port; the axis comes from both sides' counts merged."""
    concept = concepts.get_concept(key)
    unit = charts.chart_unit(concept)
    plans = (concepts.plan(key, wave),)
    sides = tuple(
        {readings[0]: count for readings, count in counter.tally(plans, wave, persons, unit).items()}
        for persons in (persons_a, persons_b)
    )
    return charts.compare_distribution(concept, unit, sides[0], sides[1], current)


def compare_crosstab(
    concepts: ConceptPlans,
    counter: ValueCounts,
    key: str,
    by: str,
    wave: int,
    persons_a: frozenset[int] | None,
    persons_b: frozenset[int],
    current: And | None,
) -> charts.CrosstabComparison:
    concept, other = concepts.get_concept(key), concepts.get_concept(by)
    unit = charts.chart_unit(concept, other)
    plans = (concepts.plan(key, wave), concepts.plan(by, wave))
    sides = tuple(
        {(readings[0], readings[1]): count for readings, count in counter.tally(plans, wave, persons, unit).items()}
        for persons in (persons_a, persons_b)
    )
    return charts.compare_crosstab(concept, other, unit, sides[0], sides[1], current)
