from __future__ import annotations

from explorer.modules.concepts import ValuePlan

from .application.ports import ConceptPlans, ValueCounts
from .application.use_cases import coverage, sample_position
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
