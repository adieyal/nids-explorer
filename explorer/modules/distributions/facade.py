from __future__ import annotations

from explorer.modules.concepts import ValuePlan

from .application.ports import ValueCounts
from .application.use_cases import sample_position
from .domain.statistics import SamplePosition


class DistributionsFacade:
    def __init__(self, counts: ValueCounts) -> None:
        self._counts = counts

    @classmethod
    def from_ports(cls, *, counts: ValueCounts) -> DistributionsFacade:
        return cls(counts)

    def position(self, plan: ValuePlan, *, current: int | None, persons: frozenset[int] | None) -> SamplePosition:
        """Where record `current` sits among `persons` (everyone if None); `plan` must have a source."""
        return sample_position(self._counts, plan, current, persons)
