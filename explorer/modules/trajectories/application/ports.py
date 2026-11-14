from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from explorer.modules.concepts import Concept, Tally, ValuePlan, WeightKind, WeightPlan
from explorer.modules.distributions import Comparison
from explorer.modules.rules import And

from ..domain.observations import Cohort, Observation, Selection, TrajectoryPlan
from .dtos import MemberPage, PersonMarks


class ConceptPlans(Protocol):  # satisfied by ConceptsFacade, as in distributions
    def get_concept(self, key: str) -> Concept: ...

    def plan(self, key: str, wave: int) -> ValuePlan: ...

    def weight_plan(self, kind: WeightKind, wave: int) -> WeightPlan: ...


@dataclass(frozen=True)
class WeightedPaths:
    paths: Mapping[tuple[Observation, ...], Tally]  # the cohort members who carry the weight, per observation path
    uncovered: int  # cohort members without it


class TrajectoryReader(Protocol):
    def values(self, plan: TrajectoryPlan, cohort: Cohort, waves: tuple[int, ...]) -> Mapping[int, Mapping[float, int]]:
        """Per requested wave, how many cohort members hold each observed value of the concept: those with evidence,
        not deceased, value not missing. Edges in the plan are ignored."""
        ...

    def paths(self, plan: TrajectoryPlan, cohort: Cohort) -> Mapping[tuple[Observation, ...], int]:
        """How many cohort members share each four-wave tuple of observations. A number's plan must have edges in
        every wave (raise ValueError otherwise)."""
        ...

    def weighted_paths(self, plan: TrajectoryPlan, cohort: Cohort, weight: WeightPlan) -> WeightedPaths:
        """`paths` for the members who carry the weight: per tuple, how many and their weight sum. A member has no
        weight when they have no row in the weight's relation, when it is null or not above zero, or, for a
        resident-only weight, when they are not resident in the weight's wave; they are counted in `uncovered`."""
        ...

    def members(
        self, plan: TrajectoryPlan, cohort: Cohort, selection: Selection, limit: int | None, offset: int
    ) -> MemberPage:
        """Cohort members matching every condition (and `selection.pid` if set), ascending pid; `limit` None is all."""
        ...

    def person(self, plans: tuple[TrajectoryPlan, ...], pid: int) -> PersonMarks:
        """One person's evidence, household and observations in every wave, for each plan."""
        ...


class BaselineCompare(Protocol):  # satisfied by DistributionsFacade
    def compare_distribution(
        self,
        key: str,
        wave: int,
        persons_a: frozenset[int] | None,
        persons_b: frozenset[int],
        current: And | None,
        weight: WeightKind | None = None,
    ) -> Comparison:
        """The concept's distribution in `wave` for both groups of people on one shared axis; with a `weight`, the
        cross-sectional estimate of each group."""
        ...
