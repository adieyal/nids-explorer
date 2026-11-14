from __future__ import annotations

from functools import lru_cache

from explorer.modules.concepts import ValuePlan, WeightKind
from explorer.modules.rules import And

from .application.ports import ConceptPlans, StatePeople, ValueCounts
from .application.use_cases import (
    compare_crosstab,
    compare_distribution,
    coverage,
    crosstab,
    distribution,
    sample_position,
    state_counts,
    weight_plan,
)
from .domain.charts import Comparison, Crosstab, CrosstabComparison, Distribution
from .domain.coverage import WaveCoverage
from .domain.states import StateCounts
from .domain.statistics import SamplePosition

STATE_PEOPLE_CACHE = 64  # (concept, wave) pairs; each holds up to two sets of about 53,000 people


class DistributionsFacade:
    def __init__(self, counts: ValueCounts, concepts: ConceptPlans) -> None:
        self._counts = counts
        self._concepts = concepts
        # The survey is read-only, so a concept in a wave holds the same people until a concept changes; the key takes
        # the concept revision (docs/design/phase6.md §9.3).
        self._cached_people = lru_cache(maxsize=STATE_PEOPLE_CACHE)(self._read_people)

    @classmethod
    def from_ports(cls, *, counts: ValueCounts, concepts: ConceptPlans) -> DistributionsFacade:
        return cls(counts, concepts)

    def position(
        self,
        plan: ValuePlan,
        *,
        current: int | None,
        persons: frozenset[int] | None,
        weight: WeightKind | None = None,
    ) -> SamplePosition:
        """Where record `current` sits among `persons` (everyone if None); `plan` must be collected. With `weight`, the
        position among the units that carry the cross-sectional weight of the plan's wave, which the result says
        (`weighting`); raises `WeightsUnavailable` for a panel weight."""
        chosen = weight_plan(self._concepts, weight, plan.wave) if weight is not None else None
        return sample_position(self._counts, plan, current, persons, chosen)

    def coverage(self, key: str) -> tuple[WaveCoverage, ...]:
        """The concept's coverage in each wave it is bound in, over everyone; raises `ConceptNotFound` if there is no
        concept called `key`."""
        return coverage(self._concepts, self._counts, key)

    def distribution(
        self,
        key: str,
        wave: int,
        persons: frozenset[int] | None,
        current: And | None,
        weight: WeightKind | None = None,
    ) -> Distribution:
        """The concept's bars in `wave` over `persons` (everyone with a record in `wave` if None), each drilling down
        from the `current` filters; raises `ConceptNotFound` if there is no concept called `key`. With `weight`, the
        units that carry the cross-sectional weight of `wave`, counted as estimates with their `n` and `weighting`
        (docs/design/phase7.md §2.4); raises `WeightsUnavailable` for a panel weight."""
        return distribution(self._concepts, self._counts, key, wave, persons, current, weight)

    def crosstab(
        self,
        key: str,
        by: str,
        wave: int,
        persons: frozenset[int] | None,
        current: And | None,
        weight: WeightKind | None = None,
    ) -> Crosstab:
        """The concept's categories against `by`'s, as `distribution` counts them (weighted as it is); raises
        `ConceptNotFound` if either concept does not exist."""
        return crosstab(self._concepts, self._counts, key, by, wave, persons, current, weight)

    def compare_distribution(
        self,
        key: str,
        wave: int,
        persons_a: frozenset[int] | None,
        persons_b: frozenset[int],
        current: And | None,
        weight: WeightKind | None = None,
    ) -> Comparison:
        """`distribution` for side A (`persons_a`, everyone if None) and side B on one axis computed over both
        (docs/design/phase4.md §5), both sides weighted as `distribution` is, each with its own `weighting`; raises
        `ConceptNotFound`."""
        return compare_distribution(self._concepts, self._counts, key, wave, persons_a, persons_b, current, weight)

    def compare_crosstab(
        self,
        key: str,
        by: str,
        wave: int,
        persons_a: frozenset[int] | None,
        persons_b: frozenset[int],
        current: And | None,
        weight: WeightKind | None = None,
    ) -> CrosstabComparison:
        """`crosstab` for both sides on shared rows and columns (weighted as `compare_distribution` is); raises
        `ConceptNotFound`."""
        return compare_crosstab(self._concepts, self._counts, key, by, wave, persons_a, persons_b, current, weight)

    def state_counts(self, keys: tuple[str, ...], state: str, persons: frozenset[int] | None) -> StateCounts:
        """For each concept, in each wave it is collected in, how many of `persons` (everyone if None) are in `state`
        and how many have any state; cached per concept and wave for everyone, then intersected with `persons`. Raises
        `InvalidStateRequest` unless there are 1 to 16 keys, each a person category concept with that state."""
        return state_counts(self._concepts, self._people, keys, state, persons)

    def _people(self, key: str, wave: int) -> StatePeople:
        return self._cached_people(key, wave, self._concepts.revision())

    def _read_people(self, key: str, wave: int, revision: int) -> StatePeople:
        del revision  # part of the cache key only
        return self._counts.state_people(self._concepts.plan(key, wave))
