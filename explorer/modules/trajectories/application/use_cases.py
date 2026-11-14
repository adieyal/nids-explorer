from __future__ import annotations

from collections.abc import Mapping, Sequence

from explorer.modules.concepts import Concept, ConceptNotFound, Tally, WeightKind, WeightPlan

from ..domain.attrition import (
    CLASS_ORDER,
    MAX_BASELINE_CONCEPTS,
    Attrition,
    AttritionClass,
    attrition_rate,
    attrition_waves,
    baseline_comparison,
    class_condition,
)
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
from ..domain.weighting import Weighting
from .dtos import MemberPage
from .errors import PersonNotFound, WeightsUnavailable
from .ports import BaselineCompare, ConceptPlans, TrajectoryReader


def build_trajectory(
    concepts: ConceptPlans,
    reader: TrajectoryReader,
    key: str,
    cohort: Cohort,
    binning: Binning | None,
    weight: WeightKind | None = None,
    end: int = WAVES[-1],
) -> Trajectory:
    """Reads the cohort's values (quantile binning only), then its observation paths, and folds them. With a `weight`,
    it also reads the covered members' weighted paths (docs/design/phase7.md §2.2): the state space, bins and `paths`
    stay unweighted, so switching weights on changes the numbers and never the axis. `end` picks the panel weight's
    wave and is used for nothing else."""
    concept = concepts.get_concept(key)
    binning, edges = _bins(concepts, reader, concept, cohort, binning)
    chosen = plan(concepts, key, edges or None)
    paths = reader.paths(chosen, cohort)
    space = state_space(concept, edges, binning, paths)
    if weight is None:
        return trajectory(key, binning, cohort, space, paths)
    weights = weight_plan(concepts, weight, cohort, end)
    found = reader.weighted_paths(chosen, cohort, weights)
    weighting = Weighting.of(weights.kind, weights.value.concept, weights.wave, found.paths.values(), found.uncovered)
    return trajectory(key, binning, cohort, space, paths, found.paths, weighting)


def weight_plan(concepts: ConceptPlans, kind: WeightKind, cohort: Cohort, end: int) -> WeightPlan:
    """The weight each member carries in every wave: the baseline wave's cross-sectional weight, or, for a cohort
    followed from wave 1, the end wave's panel weight."""
    baseline = cohort.baseline_wave
    if baseline is None:
        raise InvalidTrajectory('A trajectory follows a cohort from a baseline wave.')
    if kind is WeightKind.CROSS_SECTIONAL:
        return concepts.weight_plan(kind, baseline)
    if baseline != WAVES[0]:
        raise WeightsUnavailable(
            'Panel weights describe the wave-1 population; follow a cohort from wave 1 to use them.'
        )
    if end not in WAVES or end <= baseline:
        raise WeightsUnavailable(f'There is no panel weight in wave {end}: it starts at wave {WAVES[1]}.')
    return concepts.weight_plan(kind, end)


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


def attrition(
    concepts: ConceptPlans,
    reader: TrajectoryReader,
    compare: BaselineCompare,
    cohort: Cohort,
    at: int,
    keys: Sequence[str],
    weight: WeightKind | None = None,
) -> Attrition:
    """The cohort's attrition classes in every later wave, read from raw `interview_outcome` observations (never folded
    into a state space), and the retained against the attrited at `at`, compared at the baseline on each concept.

    With the cross-sectional `weight`, every member who carries the baseline wave's weight counts as an estimate with
    the people behind it, in every wave and in each comparison; the others are left out and counted. A panel weight
    describes only people who stayed, so it raises `WeightsUnavailable` (docs/design/phase7.md §2.2)."""
    baseline = cohort.baseline_wave
    if baseline is None:
        raise InvalidTrajectory('A trajectory follows a cohort from a baseline wave.')
    if baseline >= WAVES[-1]:
        raise InvalidTrajectory('There is no later wave to follow these people into.')
    if at not in WAVES or at <= baseline:
        raise InvalidTrajectory(f'Choose a wave after wave {baseline}, up to wave {WAVES[-1]}.')
    if len(keys) > MAX_BASELINE_CONCEPTS:
        raise InvalidTrajectory(f'Compare at most {MAX_BASELINE_CONCEPTS} concepts at the baseline.')
    for key in keys:
        try:
            concepts.get_concept(key)
        except ConceptNotFound as error:
            raise InvalidTrajectory(f'No concept is called {key!r}.') from error
    if weight is WeightKind.PANEL:
        raise WeightsUnavailable(
            "Panel weights exist only for people who stayed in the panel, so they can't describe who left. "
            'Use cross-sectional weights.'
        )
    outcomes = plan(concepts, DEATH_CONCEPT, None)
    paths: Mapping[tuple[Observation, ...], int | Tally]
    weighting = None
    if weight is None:
        counted = reader.paths(outcomes, cohort)
        paths, people = counted, sum(counted.values())
        size = Tally(people, float(people))
    else:
        weights = concepts.weight_plan(weight, baseline)
        found = reader.weighted_paths(outcomes, cohort, weights)
        paths = found.paths
        weighting = Weighting.of(
            weights.kind, weights.value.concept, weights.wave, found.paths.values(), found.uncovered
        )
        size = Tally(weighting.covered, float(weighting.population))
    waves = attrition_waves(paths, WAVES, baseline)
    counts = next(wave for wave in waves if wave.wave == at).counts
    retained, attrited = (
        frozenset(
            pid for pid, _ in reader.members(outcomes, cohort, Selection((class_condition(at, cls),)), None, 0).members
        )
        for cls in (AttritionClass.RETAINED, AttritionClass.ATTRITED)
    )
    return Attrition(
        baseline,
        at,
        size,
        waves,
        attrition_rate(
            counts[CLASS_ORDER.index(AttritionClass.RETAINED)], counts[CLASS_ORDER.index(AttritionClass.ATTRITED)]
        ),
        tuple(
            baseline_comparison(compare.compare_distribution(key, baseline, retained, attrited, None, weight))
            for key in keys
        ),
        weighting,
    )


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
