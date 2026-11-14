"""Attrition classes, the retained-versus-attrited comparison and the attrition use case with fake ports
(docs/design/phase7.md §3, ADR 0021)."""

from collections.abc import Mapping
import itertools
import unittest

from explorer.modules.concepts import (
    Binding,
    Concept,
    ConceptNotFound,
    Entity,
    Kind,
    MissingReason,
    State,
    Tally,
    ValuePlan,
    WeightKind,
    WeightPlan,
)
from explorer.modules.distributions import Bar, Category, Comparison, Distribution, SideCounts
from explorer.modules.rules import And, FixedWave, InStates, ViewWave
from explorer.modules.trajectories import (
    CLASS_ORDER,
    DEATH_CONCEPT,
    WAVES,
    AttritionClass,
    BaselineRow,
    Cohort,
    InvalidTrajectory,
    MemberPage,
    Observation,
    PersonMarks,
    Selection,
    TrajectoriesFacade,
    TrajectoryPlan,
    WaveCondition,
    WeightedPaths,
    Weighting,
    WeightsUnavailable,
    class_filter,
)
from explorer.modules.trajectories.domain.attrition import (
    OUTCOME_CLASSES,
    attrition_class,
    attrition_rate,
    attrition_waves,
    baseline_comparison,
    class_condition,
)

OUTCOME_STATES = tuple(OUTCOME_CLASSES)
DEATHS = ('household_deceased', 'deceased_this_wave', 'deceased_prior_wave')
EVERYWHERE = (Binding(WAVES, (), None, None),)
OUTCOME = Concept(
    DEATH_CONCEPT,
    DEATH_CONCEPT,
    Entity.PERSON,
    Kind.CATEGORY,
    '',
    '',
    tuple(State(s, s) for s in OUTCOME_STATES),
    EVERYWHERE,
)
GENDER = Concept(
    'gender',
    'Gender',
    Entity.PERSON,
    Kind.CATEGORY,
    '',
    '',
    (State('male', 'Male'), State('female', 'Female')),
    EVERYWHERE,
)
AGE = Concept('age', 'Age', Entity.PERSON, Kind.NUMBER, '', '', (), EVERYWHERE, buckets=(0.0, 15.0))
ABSENT = Observation(False, False, missing=MissingReason.NO_RECORD)


def outcome(state: str) -> Observation:
    return Observation(True, state in DEATHS, state=state)


def observations() -> tuple[Observation, ...]:
    """Every kind of observation of `interview_outcome` the reader can report."""
    return (
        ABSENT,
        Observation(False, True, state='deceased_this_wave'),
        Observation(True, False, missing=MissingReason.NO_RECORD),
        Observation(True, False, missing=MissingReason.UNMAPPED),
        Observation(True, True, missing=MissingReason.NO_RECORD),
        *(outcome(state) for state in OUTCOME_STATES),
    )


def matches(condition: WaveCondition, observation: Observation) -> bool:
    """`WaveCondition` semantics, as the reader applies them."""
    if condition.evidence is not None and observation.evidence != condition.evidence:
        return False
    if condition.deceased is not None and observation.deceased != condition.deceased:
        return False
    if condition.readings is None:
        return True
    readings = {('state', observation.state), ('missing', observation.missing)}
    return any(reading in readings for reading in condition.readings)


class ClassTests(unittest.TestCase):
    def test_every_outcome_state_has_its_class(self) -> None:
        expected = {
            'interviewed': AttritionClass.RETAINED,
            'refused_not_available': AttritionClass.ATTRITED,
            'household_non_response': AttritionClass.ATTRITED,
            'not_located': AttritionClass.ATTRITED,
            'moved_outside_sa': AttritionClass.ATTRITED,
            'not_tracked': AttritionClass.NOT_FOLLOWED,
            'not_co_resident': AttritionClass.NOT_FOLLOWED,
            'household_deceased': AttritionClass.DECEASED,
            'deceased_this_wave': AttritionClass.DECEASED,
            'deceased_prior_wave': AttritionClass.DECEASED,
        }
        self.assertEqual(expected, {state: attrition_class(outcome(state)) for state in OUTCOME_STATES})

    def test_precedence_no_evidence_then_deceased_then_unrecorded(self) -> None:
        self.assertIs(AttritionClass.NO_EVIDENCE, attrition_class(ABSENT))
        self.assertIs(AttritionClass.NO_EVIDENCE, attrition_class(Observation(False, True, state='deceased_this_wave')))
        self.assertIs(
            AttritionClass.DECEASED, attrition_class(Observation(True, True, missing=MissingReason.NO_RECORD))
        )
        self.assertIs(
            AttritionClass.UNRECORDED, attrition_class(Observation(True, False, missing=MissingReason.NO_RECORD))
        )

    def test_each_class_condition_selects_exactly_that_class(self) -> None:
        for cls, observation in itertools.product(CLASS_ORDER, observations()):
            with self.subTest(cls=cls, observation=observation):
                self.assertEqual(attrition_class(observation) is cls, matches(class_condition(3, cls), observation))
                self.assertEqual(3, class_condition(3, cls).wave)

    def test_class_filters_name_the_class_states_in_concept_order(self) -> None:
        self.assertEqual(
            InStates(DEATH_CONCEPT, ('interviewed',), FixedWave(4)), class_filter(4, AttritionClass.RETAINED)
        )
        attrited = class_filter(2, AttritionClass.ATTRITED)
        assert attrited is not None
        self.assertEqual(
            ('refused_not_available', 'household_non_response', 'not_located', 'moved_outside_sa'), attrited.states
        )
        self.assertIsNone(class_filter(4, AttritionClass.NO_EVIDENCE))
        self.assertIsNone(class_filter(4, AttritionClass.UNRECORDED))

    def test_rate_with_zero_denominators(self) -> None:
        self.assertIsNone(attrition_rate(Tally(0, 0.0), Tally(0, 0.0)))
        self.assertEqual(0.0, attrition_rate(Tally(3, 3.0), Tally(0, 0.0)))
        self.assertEqual(100.0, attrition_rate(Tally(0, 0.0), Tally(2, 2.0)))
        self.assertEqual(25.0, attrition_rate(Tally(3, 3.0), Tally(1, 1.0)))

    def test_waves_after_the_baseline_count_every_member_once(self) -> None:
        interviewed, refused = outcome('interviewed'), outcome('refused_not_available')
        paths = {
            (ABSENT, interviewed, refused, outcome('deceased_prior_wave')): 2,
            (interviewed, interviewed, ABSENT, refused): 3,
        }
        waves = attrition_waves(paths, WAVES, 2)
        self.assertEqual([3, 4], [wave.wave for wave in waves])
        self.assertEqual([0, 2, 0, 0, 3, 0], [tally.n for tally in waves[0].counts])
        self.assertEqual([0, 3, 0, 2, 0, 0], [tally.n for tally in waves[1].counts])


def tally(count: int) -> Tally:
    return Tally(count, float(count))


def category(key: str, label: str) -> Category:
    return Category(key, label, InStates('gender', (key,), ViewWave()))


def gender_comparison(retained: tuple[int, int], attrited: tuple[int, int]) -> Comparison:
    bars = tuple(
        Bar(category(key, label), count, None, And(()))
        for (key, label), count in zip((('male', 'Male'), ('female', 'Female')), retained, strict=True)
    )
    side = Distribution(GENDER, Entity.PERSON, sum(retained), bars, {MissingReason.NO_RECORD: 4}, None, None)
    return Comparison(side, SideCounts(sum(attrited), attrited, (None, None), {MissingReason.MISSING_CODE: 1}, None))


class BaselineComparisonTests(unittest.TestCase):
    def test_rows_follow_the_shared_axis_with_a_rate_each(self) -> None:
        found = baseline_comparison(gender_comparison((30, 0), (10, 0)))
        self.assertEqual(('gender', Entity.PERSON), (found.concept, found.unit))
        self.assertEqual(
            (
                BaselineRow('male', 'Male', tally(30), tally(10), 25.0),
                BaselineRow('female', 'Female', tally(0), tally(0), None),
            ),
            found.rows,
        )
        self.assertEqual((tally(4), tally(1)), found.missing)
        self.assertIsNone(found.medians)


class FakePlans:
    def get_concept(self, key: str) -> Concept:
        found = {concept.key: concept for concept in (OUTCOME, GENDER, AGE)}.get(key)
        if found is None:
            raise ConceptNotFound(key)
        return found

    def plan(self, key: str, wave: int) -> ValuePlan:
        found = self.get_concept(key)
        return ValuePlan(key, wave, found.entity, found.kind, (), None, None)

    def weight_plan(self, kind: WeightKind, wave: int) -> WeightPlan:
        raise AssertionError('attrition reads no weight')


class FakeReader:
    def __init__(
        self, paths: Mapping[tuple[Observation, ...], int], members: Mapping[AttritionClass, tuple[int, ...]]
    ) -> None:
        self._paths = paths
        self._members = members
        self.path_calls: list[tuple[TrajectoryPlan, Cohort]] = []
        self.member_calls: list[tuple[Selection, int | None, int]] = []

    def values(self, plan: TrajectoryPlan, cohort: Cohort, waves: tuple[int, ...]) -> Mapping[int, Mapping[float, int]]:
        raise AssertionError('attrition reads no values')

    def paths(self, plan: TrajectoryPlan, cohort: Cohort) -> Mapping[tuple[Observation, ...], int]:
        self.path_calls.append((plan, cohort))
        return self._paths

    def weighted_paths(self, plan: TrajectoryPlan, cohort: Cohort, weight: WeightPlan) -> WeightedPaths:
        raise AssertionError('attrition reads no weight')

    def members(
        self, plan: TrajectoryPlan, cohort: Cohort, selection: Selection, limit: int | None, offset: int
    ) -> MemberPage:
        self.member_calls.append((selection, limit, offset))
        (condition,) = selection.conditions
        cls = next(cls for cls in CLASS_ORDER if class_condition(condition.wave, cls) == condition)
        pids = self._members[cls]
        return MemberPage(len(pids), tuple((pid, ()) for pid in pids))

    def person(self, plans: tuple[TrajectoryPlan, ...], pid: int) -> PersonMarks:
        raise AssertionError('attrition reads no person')


class FakeCompare:
    def __init__(self) -> None:
        self.calls: list[tuple[str, int, frozenset[int] | None, frozenset[int], And | None]] = []
        self.weights: list[WeightKind | None] = []

    def compare_distribution(
        self,
        key: str,
        wave: int,
        persons_a: frozenset[int] | None,
        persons_b: frozenset[int],
        current: And | None,
        weight: WeightKind | None = None,
    ) -> Comparison:
        self.calls.append((key, wave, persons_a, persons_b, current))
        self.weights.append(weight)
        return gender_comparison((2, 1), (1, 0))


class AttritionUseCaseTests(unittest.TestCase):
    def setUp(self) -> None:
        interviewed, refused, located = outcome('interviewed'), outcome('refused_not_available'), outcome('not_located')
        paths = {
            (interviewed, interviewed, interviewed, interviewed): 3,
            (interviewed, refused, interviewed, located): 1,
            (interviewed, ABSENT, ABSENT, ABSENT): 2,
        }
        self.reader = FakeReader(paths, {AttritionClass.RETAINED: (1, 2, 3), AttritionClass.ATTRITED: (4,)})
        self.compare = FakeCompare()
        self.facade = TrajectoriesFacade.from_ports(reader=self.reader, concepts=FakePlans(), compare=self.compare)
        self.cohort = Cohort(1, frozenset({1, 2, 3, 4, 5, 6}))

    def test_one_paths_call_two_members_calls_and_one_compare_per_key(self) -> None:
        found = self.facade.attrition(self.cohort, 4, ('gender', 'age'))
        ((plan, cohort),) = self.reader.path_calls
        self.assertEqual((DEATH_CONCEPT, self.cohort), (plan.concept, cohort))
        self.assertTrue(all(wave.edges is None for wave in plan.waves))
        self.assertEqual(
            [
                (Selection((class_condition(4, AttritionClass.RETAINED),)), None, 0),
                (Selection((class_condition(4, AttritionClass.ATTRITED),)), None, 0),
            ],
            self.reader.member_calls,
        )
        retained, attrited = frozenset({1, 2, 3}), frozenset({4})
        self.assertEqual(
            [('gender', 1, retained, attrited, None), ('age', 1, retained, attrited, None)], self.compare.calls
        )
        self.assertEqual((1, 4, tally(6)), (found.baseline_wave, found.at, found.size))
        self.assertEqual([2, 3, 4], [wave.wave for wave in found.waves])
        self.assertEqual([3, 1, 0, 0, 2, 0], [count.n for count in found.waves[2].counts])
        self.assertEqual(25.0, found.rate)
        self.assertEqual(2, len(found.comparisons))

    def test_invalid_requests_raise(self) -> None:
        for cohort, at, keys in (
            (self.cohort, 1, ('gender',)),
            (self.cohort, 5, ('gender',)),
            (Cohort(2, None), 2, ('gender',)),
            (Cohort(4, None), 4, ('gender',)),
            (Cohort(None, frozenset({1})), 4, ('gender',)),
            (self.cohort, 4, ('gender',) * 13),
            (self.cohort, 4, ('nope',)),
        ):
            with (
                self.subTest(baseline=cohort.baseline_wave, at=at, keys=keys[:2]),
                self.assertRaises(InvalidTrajectory),
            ):
                self.facade.attrition(cohort, at, keys)
        self.assertEqual([], self.reader.path_calls)

    def test_twelve_keys_are_allowed(self) -> None:
        self.facade.attrition(self.cohort, 2, ('gender',) * 12)
        self.assertEqual(12, len(self.compare.calls))


WEIGHT_VALUE = ValuePlan('household_weight', 1, Entity.HOUSEHOLD, Kind.NUMBER, (), None, None)
BASELINE_WEIGHT = WeightPlan(WeightKind.CROSS_SECTIONAL, 1, WEIGHT_VALUE, True)


class WeightedPlans(FakePlans):
    def __init__(self) -> None:
        self.asked: list[tuple[WeightKind, int]] = []

    def weight_plan(self, kind: WeightKind, wave: int) -> WeightPlan:
        self.asked.append((kind, wave))
        return BASELINE_WEIGHT


class WeightedReader(FakeReader):
    def __init__(self, covered: Mapping[tuple[Observation, ...], Tally], uncovered: int) -> None:
        super().__init__({}, {AttritionClass.RETAINED: (1, 2), AttritionClass.ATTRITED: (3,)})
        self._covered = covered
        self._uncovered = uncovered
        self.weights: list[WeightPlan] = []

    def paths(self, plan: TrajectoryPlan, cohort: Cohort) -> Mapping[tuple[Observation, ...], int]:
        raise AssertionError('a weighted attrition reads the weighted paths only')

    def weighted_paths(self, plan: TrajectoryPlan, cohort: Cohort, weight: WeightPlan) -> WeightedPaths:
        self.weights.append(weight)
        return WeightedPaths(self._covered, self._uncovered)


class WeightedAttritionTests(unittest.TestCase):
    def setUp(self) -> None:
        interviewed, refused = outcome('interviewed'), outcome('refused_not_available')
        self.reader = WeightedReader(
            {
                (interviewed, interviewed, interviewed, interviewed): Tally(3, 300.6),
                (interviewed, refused, interviewed, refused): Tally(1, 100.0),
                (interviewed, ABSENT, ABSENT, ABSENT): Tally(2, 50.0),
            },
            4,
        )
        self.plans, self.compare = WeightedPlans(), FakeCompare()
        self.facade = TrajectoriesFacade.from_ports(reader=self.reader, concepts=self.plans, compare=self.compare)
        self.cohort = Cohort(1, frozenset(range(1, 11)))

    def test_the_baseline_waves_weight_counts_every_member_in_every_wave(self) -> None:
        found = self.facade.attrition(self.cohort, 4, ('gender',), WeightKind.CROSS_SECTIONAL)
        self.assertEqual([(WeightKind.CROSS_SECTIONAL, 1)], self.plans.asked)
        self.assertEqual([BASELINE_WEIGHT], self.reader.weights)
        self.assertEqual(Weighting(WeightKind.CROSS_SECTIONAL, 'household_weight', 1, 6, 4, 451), found.weighting)
        self.assertEqual(Tally(6, 451.0), found.size)
        last = found.waves[2].counts
        self.assertEqual([3, 1, 0, 0, 2, 0], [count.n for count in last])
        self.assertEqual([300.6, 100.0, 0.0, 0.0, 50.0, 0.0], [count.weight for count in last])
        self.assertAlmostEqual(100 * 100.0 / 400.6, found.rate or 0.0)

    def test_the_comparison_is_asked_for_at_the_baseline_with_the_same_weight(self) -> None:
        self.facade.attrition(self.cohort, 4, ('gender', 'age'), WeightKind.CROSS_SECTIONAL)
        retained, attrited = frozenset({1, 2}), frozenset({3})
        self.assertEqual(
            [('gender', 1, retained, attrited, None), ('age', 1, retained, attrited, None)], self.compare.calls
        )
        self.assertEqual({WeightKind.CROSS_SECTIONAL}, set(self.compare.weights))

    def test_a_weighted_comparison_keeps_the_units_behind_each_estimate(self) -> None:
        estimate = Comparison(
            Distribution(
                GENDER,
                Entity.PERSON,
                300,
                (
                    Bar(category('male', 'Male'), 200, None, And(()), 20),
                    Bar(category('female', 'Female'), 100, None, And(()), 11),
                ),
                {MissingReason.NO_RECORD: 40},
                None,
                None,
                31,
                {MissingReason.NO_RECORD: 4},
                Weighting(WeightKind.CROSS_SECTIONAL, 'household_weight', 1, 35, 2, 340),
            ),
            SideCounts(
                80,
                (60, 20),
                (None, None),
                {MissingReason.MISSING_CODE: 10},
                None,
                9,
                (6, 2),
                {MissingReason.MISSING_CODE: 1},
                Weighting(WeightKind.CROSS_SECTIONAL, 'household_weight', 1, 10, 0, 90),
            ),
        )
        found = baseline_comparison(estimate)
        self.assertEqual(
            (
                BaselineRow('male', 'Male', Tally(20, 200.0), Tally(6, 60.0), 100 * 60 / 260),
                BaselineRow('female', 'Female', Tally(11, 100.0), Tally(2, 20.0), 100 * 20 / 120),
            ),
            found.rows,
        )
        self.assertEqual((Tally(4, 40.0), Tally(1, 10.0)), found.missing)

    def test_panel_weights_cannot_describe_who_left(self) -> None:
        with self.assertRaisesRegex(WeightsUnavailable, "can't describe who left"):
            self.facade.attrition(self.cohort, 4, ('gender',), WeightKind.PANEL)
        self.assertEqual([], self.reader.weights)

    def test_the_waves_tally_helper_accepts_counts_and_tallies_alike(self) -> None:
        interviewed = outcome('interviewed')
        paths = {(ABSENT, interviewed, interviewed, interviewed): 2}
        weighted = {(ABSENT, interviewed, interviewed, interviewed): Tally(2, 2.0)}
        self.assertEqual(attrition_waves(paths, WAVES, 1), attrition_waves(weighted, WAVES, 1))


if __name__ == '__main__':
    unittest.main()
