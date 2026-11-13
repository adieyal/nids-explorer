from __future__ import annotations

from collections.abc import Mapping, Sequence

from .application.dtos import MemberPage
from .application.ports import ConceptPlans, TrajectoryReader
from .application.use_cases import build_trajectory, compare_trajectories, select_members, state_paths, timeline
from .domain import trajectory as trajectories
from .domain.binning import Binning
from .domain.observations import Cohort
from .domain.timeline import PersonTimeline
from .domain.trajectory import Flow, Trajectory, TransitionMatrix


class TrajectoriesFacade:
    def __init__(self, reader: TrajectoryReader, concepts: ConceptPlans) -> None:
        self._reader = reader
        self._concepts = concepts

    @classmethod
    def from_ports(cls, *, reader: TrajectoryReader, concepts: ConceptPlans) -> TrajectoriesFacade:
        return cls(reader, concepts)

    def trajectory(self, key: str, cohort: Cohort, binning: Binning | None) -> Trajectory:
        """`binning` None picks the default. Raises `ConceptNotFound`, or `InvalidTrajectory` for binning on a
        category, fixed bins without buckets or with too many, or a cohort without a baseline wave."""
        return build_trajectory(self._concepts, self._reader, key, cohort, binning)

    def compare(
        self, key: str, cohort_a: Cohort, cohort_b: Cohort, binning: Binning | None
    ) -> tuple[Trajectory, Trajectory]:
        """`trajectory` for both cohorts on one state space computed over both. Raises as `trajectory` does, and
        `InvalidTrajectory` when the cohorts' baseline waves differ."""
        return compare_trajectories(self._concepts, self._reader, key, cohort_a, cohort_b, binning)

    def matrix(self, trajectory: Trajectory, from_wave: int, to_wave: int) -> TransitionMatrix:
        """Raises `InvalidTrajectory` unless both waves exist and `from_wave` is the earlier."""
        return trajectories.matrix(trajectory, from_wave, to_wave)

    def flows(self, trajectory: Trajectory) -> tuple[Flow, ...]:
        return trajectories.flows(trajectory)

    def members(
        self,
        trajectory: Trajectory,
        cohort: Cohort,
        at: Mapping[int, str],
        pid: int | None,
        limit: int | None,
        offset: int,
    ) -> MemberPage:
        """The cohort members in state `at[wave]` in every wave of `at` (and person `pid` if set), ascending pid;
        `limit` None is all. `at` maps waves to state keys of `trajectory`; `InvalidTrajectory` for an unknown wave or
        key."""
        return select_members(self._concepts, self._reader, trajectory, cohort, at, pid, limit, offset)

    def state_paths(self, trajectory: Trajectory, page: MemberPage) -> tuple[tuple[int, tuple[int, ...]], ...]:
        """Each member's state index per wave."""
        return state_paths(trajectory, page)

    def timeline(self, pid: int, domain_keys: Sequence[str]) -> PersonTimeline:
        """Raises `PersonNotFound` when the person has no person_wave row in any wave."""
        return timeline(self._concepts, self._reader, pid, domain_keys)
