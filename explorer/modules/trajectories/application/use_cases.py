from __future__ import annotations

from collections.abc import Mapping, Sequence

from explorer.modules.concepts import Concept, ConceptNotFound

from ..domain.binning import Binning, bin_edges, default_binning
from ..domain.observations import (
    DEATH_CONCEPT,
    DEATH_STATES,
    WAVES,
    Cohort,
    InvalidTrajectory,
    Observation,
    Selection,
    TrajectoryPlan,
    WavePlan,
)
from ..domain.states import state_space
from ..domain.timeline import PersonTimeline, person_timeline, timeline_keys
from ..domain.trajectory import Trajectory, trajectory
from .dtos import MemberPage
from .errors import PersonNotFound
from .ports import ConceptPlans, TrajectoryReader


def build_trajectory(
    concepts: ConceptPlans, reader: TrajectoryReader, key: str, cohort: Cohort, binning: Binning | None
) -> Trajectory:
    """Reads the cohort's values (quantile binning only), then its observation paths, and folds them."""
    concept = concepts.get_concept(key)
    binning, edges = _bins(concepts, reader, concept, cohort, binning)
    paths = reader.paths(plan(concepts, key, edges or None), cohort)
    return trajectory(key, binning, cohort, state_space(concept, edges, binning, paths), paths)


def compare_trajectories(
    concepts: ConceptPlans,
    reader: TrajectoryReader,
    key: str,
    cohort_a: Cohort,
    cohort_b: Cohort,
    binning: Binning | None,
) -> tuple[Trajectory, Trajectory]:
    """Both cohorts on one state space (docs/design/phase4.md §5): bins from the values of both cohorts together,
    states from both sides' paths merged. The cohorts must share a baseline wave."""
    if cohort_a.baseline_wave != cohort_b.baseline_wave:
        raise InvalidTrajectory('Compared cohorts are followed from the same baseline wave.')
    persons = None if cohort_a.persons is None or cohort_b.persons is None else cohort_a.persons | cohort_b.persons
    concept = concepts.get_concept(key)
    binning, edges = _bins(concepts, reader, concept, Cohort(cohort_a.baseline_wave, persons), binning)
    chosen = plan(concepts, key, edges or None)
    paths_a, paths_b = reader.paths(chosen, cohort_a), reader.paths(chosen, cohort_b)
    merged = dict(paths_a)
    for path, count in paths_b.items():
        merged[path] = merged.get(path, 0) + count
    space = state_space(concept, edges, binning, merged)
    return trajectory(key, binning, cohort_a, space, paths_a), trajectory(key, binning, cohort_b, space, paths_b)


def _bins(
    concepts: ConceptPlans, reader: TrajectoryReader, concept: Concept, cohort: Cohort, binning: Binning | None
) -> tuple[Binning | None, dict[int, tuple[float, ...]]]:
    """The binning and each wave's bin edges for the cohort; a category has neither."""
    if cohort.baseline_wave is None:
        raise InvalidTrajectory('A trajectory follows a cohort from a baseline wave.')
    default = default_binning(concept)
    if default is None:
        if binning is not None:
            raise InvalidTrajectory(f'{concept.key} is a category; binning applies to numbers only.')
        return None, {}
    binning = binning or default
    waves = {Binning.FIXED: (), Binning.BASELINE: (cohort.baseline_wave,), Binning.WAVE: WAVES}[binning]
    values = reader.values(plan(concepts, concept.key, None), cohort, waves) if waves else {}
    return binning, bin_edges(concept, binning, values, cohort.baseline_wave)


def select_members(
    concepts: ConceptPlans,
    reader: TrajectoryReader,
    built: Trajectory,
    cohort: Cohort,
    at: Mapping[int, str],
    pid: int | None,
    limit: int | None,
    offset: int,
) -> MemberPage:
    """The cohort members in the states `at` names, by `built`'s state space; nothing is rebuilt."""
    conditions = tuple(built.space.condition(wave, key) for wave, key in sorted(at.items()))
    edges = dict(built.space.edges) or None
    return reader.members(plan(concepts, built.concept, edges), cohort, Selection(conditions, pid), limit, offset)


def state_paths(built: Trajectory, page: MemberPage) -> tuple[tuple[int, tuple[int, ...]], ...]:
    return tuple(
        (pid, tuple(built.space.index(observation) for observation in observations))
        for pid, observations in page.members
    )


def timeline(concepts: ConceptPlans, reader: TrajectoryReader, pid: int, domain_keys: Sequence[str]) -> PersonTimeline:
    keys = timeline_keys(domain_keys)
    existing: list[str] = []
    for key in keys:
        try:
            concepts.get_concept(key)
        except ConceptNotFound:
            continue
        existing.append(key)
    marks = reader.person(tuple(plan(concepts, key, None) for key in existing), pid)
    if not any(marks.evidence):
        raise PersonNotFound(f'Person {pid} has no record in any wave.')
    observations: dict[str, tuple[Observation, ...]] = dict(zip(existing, marks.observations, strict=True))
    return person_timeline(pid, keys, marks.evidence, marks.households, observations)


def plan(concepts: ConceptPlans, key: str, edges: Mapping[int, tuple[float, ...]] | None) -> TrajectoryPlan:
    """The concept and the death concept in every wave; numbers are binned at `edges` (raw values when None)."""
    return TrajectoryPlan(
        key,
        tuple(
            WavePlan(
                wave,
                concepts.plan(key, wave),
                concepts.plan(DEATH_CONCEPT, wave),
                None if edges is None else edges[wave],
            )
            for wave in WAVES
        ),
        DEATH_STATES,
    )
