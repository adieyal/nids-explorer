from __future__ import annotations

from explorer.modules.concepts import ValuePlan
from explorer.modules.rules import And

from .application.ports import ConceptPlans, ValueCounts
from .application.use_cases import coverage, crosstab, distribution, sample_position
from .domain.charts import Crosstab, Distribution
from .domain.coverage import WaveCoverage
from .domain.statistics import SamplePosition


class DistributionsFacade:
    def __init__(self, counts: ValueCounts, concepts: ConceptPlans) -> None:
        self._counts = counts
        self._concepts = concepts

    @classmethod
    def from_ports(cls, *, counts: ValueCounts, concepts: ConceptPlans) -> DistributionsFacade:
        return cls(counts, concepts)

    def position(self, plan: ValuePlan, *, current: int | None, persons: frozenset[int] | None) -> SamplePosition:
        """Where record `current` sits among `persons` (everyone if None); `plan` must have a source."""
        return sample_position(self._counts, plan, current, persons)

    def coverage(self, key: str) -> tuple[WaveCoverage, ...]:
        """The concept's coverage in each wave it is bound in, over everyone; raises `ConceptNotFound` if there is no
        concept called `key`."""
        return coverage(self._concepts, self._counts, key)

    def distribution(self, key: str, wave: int, persons: frozenset[int] | None, current: And | None) -> Distribution:
        """The concept's bars in `wave` over `persons` (everyone with a record in `wave` if None), each drilling down
        from the `current` filters; raises `ConceptNotFound` if there is no concept called `key`."""
        return distribution(self._concepts, self._counts, key, wave, persons, current)

    def crosstab(self, key: str, by: str, wave: int, persons: frozenset[int] | None, current: And | None) -> Crosstab:
        """The concept's categories against `by`'s, as `distribution` counts them; raises `ConceptNotFound` if either
        concept does not exist."""
        return crosstab(self._concepts, self._counts, key, by, wave, persons, current)
