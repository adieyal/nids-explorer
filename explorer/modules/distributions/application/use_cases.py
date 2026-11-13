from __future__ import annotations

from explorer.modules.concepts import Kind, ValuePlan

from ..domain.coverage import WaveCoverage, wave_coverage
from ..domain.statistics import SamplePosition, category_shares, numeric_position, same_percent
from .ports import ConceptPlans, GroupCounts, ValueCounts


def sample_position(
    counter: ValueCounts, plan: ValuePlan, current: int | None, persons: frozenset[int] | None
) -> SamplePosition:
    counts = counter.counts(plan, persons, current)
    source = counts.current.source if counts.current is not None else plan.sources[0]
    group = next((item for item in counts.groups if item.group == source.group), GroupCounts(source.group, {}, 0))
    value = counts.current.value if counts.current is not None and counts.current.missing_reason is None else None
    total = sum(group.values.values()) + group.unusable
    if plan.kind is Kind.CATEGORY:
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
