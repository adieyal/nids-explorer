"""Trajectory use cases and facade with fake ports, reproducing the PR 0 payload fixtures (phase3.md §4.8, §8)."""

from collections.abc import Mapping
import json
from pathlib import Path
import unittest

from explorer.modules.concepts import (
    Binding,
    Concept,
    ConceptNotFound,
    Entity,
    Kind,
    MissingReason,
    State,
    ValuePlan,
    WeightKind,
    WeightPlan,
)
from explorer.modules.distributions import Comparison
from explorer.modules.rules import And
from explorer.modules.trajectories import (
    DEATH_CONCEPT,
    WAVES,
    Binning,
    Cohort,
    InvalidTrajectory,
    MemberPage,
    Observation,
    PersonMarks,
    PersonNotFound,
    PersonTimeline,
    Selection,
    StateKind,
    TrajectoriesFacade,
    Trajectory,
    TrajectoryPlan,
    WaveCondition,
    WeightedPaths,
)

type Json = dict[str, 'Json'] | list['Json'] | str | int | float | bool | None
type Paths = dict[tuple[Observation, ...], int]

FIXTURES = Path(__file__).parent / 'fixtures' / 'trajectories'
INCOME_BUCKETS = (0.0, 2000.0, 5000.0, 10000.0, 20000.0)
DEAD = Observation(True, True, missing=MissingReason.NO_RECORD)
ABSENT = Observation(False, False, missing=MissingReason.NO_RECORD)
EVERYWHERE = (Binding(WAVES, (), None, None),)


def load(name: str) -> dict[str, Json]:
    loaded = json.loads((FIXTURES / f'{name}.json').read_text(encoding='utf-8'))
    assert isinstance(loaded, dict)
    return loaded


def concept(key: str, kind: Kind, states: tuple[State, ...] = (), buckets: tuple[float, ...] = ()) -> Concept:
    entity = Entity.HOUSEHOLD if key.startswith('household') else Entity.PERSON
    return Concept(key, key, entity, kind, '', '', states, EVERYWHERE, buckets=buckets)


INCOME = concept('household_income', Kind.MONEY, buckets=INCOME_BUCKETS)
SPENDING = concept('household_spending', Kind.MONEY)
OUTCOME = concept(
    DEATH_CONCEPT, Kind.CATEGORY, (State('interviewed', 'Interviewed'), State('deceased_this_wave', 'Deceased'))
)
AGE = concept('age', Kind.NUMBER, buckets=(0.0, 15.0, 65.0))
WORKED = concept('adult.a_xyz', Kind.CATEGORY, (State('1', 'Yes'), State('2', 'No')))
EDUCATION = concept('education', Kind.CATEGORY, tuple(State(f'e{index}', f'Level {index}') for index in range(10)))


class FakePlans:
    def __init__(self, *concepts: Concept) -> None:
        self._concepts = {item.key: item for item in concepts}

    def get_concept(self, key: str) -> Concept:
        if key not in self._concepts:
            raise ConceptNotFound(key)
        return self._concepts[key]

    def plan(self, key: str, wave: int) -> ValuePlan:
        item = self._concepts[key]
        return ValuePlan(key, wave, item.entity, item.kind, (), None, None)

    def weight_plan(self, kind: WeightKind, wave: int) -> WeightPlan:
        raise AssertionError('an unweighted trajectory reads no weight')


class FakeReader:
    def __init__(
        self,
        paths: Paths | None = None,
        values: Mapping[int, Mapping[float, int]] | None = None,
        page: MemberPage | None = None,
        marks: PersonMarks | None = None,
    ) -> None:
        self._paths = paths or {}
        self._values = values or {}
        self._page = page or MemberPage(0, ())
        self._marks = marks
        self.value_calls: list[tuple[TrajectoryPlan, Cohort, tuple[int, ...]]] = []
        self.path_calls: list[tuple[TrajectoryPlan, Cohort]] = []
        self.member_calls: list[tuple[TrajectoryPlan, Cohort, Selection, int | None, int]] = []
        self.person_calls: list[tuple[tuple[TrajectoryPlan, ...], int]] = []

    def values(self, plan: TrajectoryPlan, cohort: Cohort, waves: tuple[int, ...]) -> Mapping[int, Mapping[float, int]]:
        self.value_calls.append((plan, cohort, waves))
        return {wave: self._values.get(wave, {}) for wave in waves}

    def paths(self, plan: TrajectoryPlan, cohort: Cohort) -> Mapping[tuple[Observation, ...], int]:
        self.path_calls.append((plan, cohort))
        return self._paths

    def weighted_paths(self, plan: TrajectoryPlan, cohort: Cohort, weight: WeightPlan) -> WeightedPaths:
        raise AssertionError('an unweighted trajectory reads no weight')

    def members(
        self, plan: TrajectoryPlan, cohort: Cohort, selection: Selection, limit: int | None, offset: int
    ) -> MemberPage:
        self.member_calls.append((plan, cohort, selection, limit, offset))
        return self._page

    def person(self, plans: tuple[TrajectoryPlan, ...], pid: int) -> PersonMarks:
        self.person_calls.append((plans, pid))
        if self._marks is None:
            return PersonMarks((False,) * 4, (None,) * 4, tuple((ABSENT,) * 4 for _ in plans))
        return self._marks


class UnusedCompare:
    """Only attrition compares distributions (tests/test_trajectories_attrition.py)."""

    def compare_distribution(
        self,
        key: str,
        wave: int,
        persons_a: frozenset[int] | None,
        persons_b: frozenset[int],
        current: And | None,
        weight: WeightKind | None = None,
    ) -> Comparison:
        raise AssertionError('a trajectory compares no distributions')


def facade(reader: FakeReader, *concepts: Concept) -> TrajectoriesFacade:
    """The death concept is always known, as every plan reads it."""
    return TrajectoriesFacade.from_ports(reader=reader, concepts=FakePlans(OUTCOME, *concepts), compare=UnusedCompare())


def same(observation: Observation) -> tuple[Observation, ...]:
    return (observation,) * len(WAVES)


def binned(index: int) -> Observation:
    return Observation(True, False, bin=index)


def mapping(value: Json) -> dict[str, Json]:
    assert isinstance(value, dict)
    return value


def items(value: Json) -> list[Json]:
    assert isinstance(value, list)
    return value


def integer(value: Json) -> int:
    assert isinstance(value, int)
    return value


def income_observation(state: int) -> Observation:
    """The observation behind a dots.json state index (bins 1–5, then missing, deceased, no evidence)."""
    if state < 5:
        return binned(state + 1)
    return (Observation(True, False, missing=MissingReason.MISSING_CODE), DEAD, ABSENT)[state - 5]


def dots_raw_paths(dots: dict[str, Json]) -> Paths:
    """Raw observation paths behind dots.json: each missing person-wave gets a reason, so that the per-wave missing
    breakdown matches the fixture's."""
    budgets = [
        {MissingReason(reason): integer(count) for reason, count in mapping(mapping(wave)['missing']).items()}
        for wave in items(dots['waves'])
    ]
    partial: list[tuple[tuple[Observation, ...], list[int], int]] = [
        ((), [integer(index) for index in items(path)[:4]], integer(items(path)[4]))
        for path in items(mapping(dots['dots'])['paths'])
    ]
    for position in range(len(WAVES)):
        extended: list[tuple[tuple[Observation, ...], list[int], int]] = []
        for prefix, path, count in partial:
            if path[position] != 5:
                extended.append(((*prefix, income_observation(path[position])), path, count))
                continue
            budget = budgets[position]
            while count:
                reason = next(reason for reason, left in budget.items() if left)
                taken = min(count, budget[reason])
                budget[reason] -= taken
                count -= taken
                extended.append(((*prefix, Observation(True, False, missing=reason)), path, taken))
        partial = extended
    raw: Paths = {}
    for observations, _, count in partial:
        raw[observations] = raw.get(observations, 0) + count
    return raw


def wire_states(built: Trajectory) -> list[Json]:
    found: list[Json] = []
    for state in built.space.states:
        item: dict[str, Json] = {'key': state.key}
        if state.label is not None:
            item['label'] = state.label
        item['kind'] = state.kind.value
        if state.bounds:
            item['bounds'] = [None if bounds is None else [bounds[0], bounds[1]] for bounds in state.bounds]
        if state.members:
            item['members'] = list(state.members)
        found.append(item)
    return found


class FixtureTests(unittest.TestCase):
    """dots.json, matrix.json, sankey.json and people.json rebuilt from fake ports."""

    def setUp(self) -> None:
        self.dots = load('dots')
        self.reader = FakeReader(dots_raw_paths(self.dots))
        self.trajectories = facade(self.reader, INCOME)
        self.built = self.trajectories.trajectory('household_income', Cohort(1, None), None)

    def test_header_states_and_wave_counts(self) -> None:
        self.assertEqual((self.dots['concept'], self.dots['binning']), (self.built.concept, self.built.binning))
        self.assertEqual((self.dots['baseline_wave'], self.dots['size']), (self.built.baseline_wave, self.built.size))
        self.assertEqual(self.dots['states'], wire_states(self.built))
        waves = [
            {
                'wave': wave.wave,
                'counts': list(wave.counts),
                'missing': {reason.value: count for reason, count in wave.missing.items()},
            }
            for wave in self.built.waves
        ]
        self.assertEqual(self.dots['waves'], waves)

    def test_dot_paths(self) -> None:
        paths = [[*path, count] for path, count in self.built.paths.items()]
        self.assertEqual(sorted(items(mapping(self.dots['dots'])['paths'])), sorted(paths))
        self.assertEqual(sorted(self.built.paths.values(), reverse=True), list(self.built.paths.values()))

    def test_matrix(self) -> None:
        expected = mapping(load('matrix')['matrix'])
        found = self.trajectories.matrix(self.built, integer(expected['from']), integer(expected['to']))
        self.assertEqual(expected['counts'], [list(row) for row in found.counts])
        rounded = [[None if cell is None else round(cell, 2) for cell in row] for row in found.row_percent]
        self.assertEqual(expected['row_percent'], rounded)

    def test_flows(self) -> None:
        flows = [[flow.from_wave, flow.source, flow.target, flow.count] for flow in self.trajectories.flows(self.built)]
        self.assertEqual(sorted(items(load('sankey')['flows'])), flows)

    def test_people_page(self) -> None:
        people = load('people')
        rows = [items(row) for row in items(people['people'])]
        page = MemberPage(
            integer(people['total']),
            tuple(
                (integer(row[0]), tuple(income_observation(integer(index)) for index in items(row[1]))) for row in rows
            ),
        )
        reader = FakeReader(page=page)
        trajectories = facade(reader, INCOME)
        found = trajectories.members(self.built, Cohort(1, None), {2: '2000..<5000', 1: '0..<2000'}, None, 40, 40)
        self.assertEqual(self.trajectories.matrix(self.built, 1, 2).counts[0][1], found.total)
        plan, _, selection, limit, offset = reader.member_calls[0]
        self.assertEqual((40, 40), (limit, offset))
        self.assertEqual([INCOME_BUCKETS] * 4, [wave.edges for wave in plan.waves])
        self.assertEqual(
            (
                WaveCondition(1, True, False, frozenset({('bin', 1)})),
                WaveCondition(2, True, False, frozenset({('bin', 2)})),
            ),
            selection.conditions,
        )
        paths = [[pid, list(path)] for pid, path in trajectories.state_paths(self.built, found)]
        self.assertEqual(people['people'], paths)


def wire_timeline(timeline: PersonTimeline) -> dict[str, Json]:
    def cell(observation: Observation | None) -> Json:
        if observation is None:
            return None
        if observation.missing is not None:
            return {'missing': observation.missing.value}
        if observation.value is not None:
            return int(observation.value) if observation.value.is_integer() else observation.value
        return observation.state

    rows: list[Json] = [
        {'concept': row.concept, 'removed': True}
        if row.cells is None
        else {'concept': row.concept, 'cells': [cell(observation) for observation in row.cells]}
        for row in timeline.rows
    ]
    waves: list[Json] = [{'wave': wave.wave, 'status': wave.status, 'hhid': wave.hhid} for wave in timeline.waves]
    return {'pid': timeline.pid, 'waves': waves, 'rows': rows}


class TimelineTests(unittest.TestCase):
    def test_timeline_fixture(self) -> None:
        def observed(
            state: str | None = None, value: float | None = None, missing: MissingReason | None = None
        ) -> Observation:
            return Observation(True, False, state=state, value=value, missing=missing)

        dead = Observation(True, True, state='deceased_this_wave')
        marks = PersonMarks(
            (True, True, True, False),
            (101011, 201455, None, None),
            (
                (observed(state='interviewed'), observed(state='interviewed'), dead, ABSENT),
                (observed(value=41.0), observed(value=43.0), DEAD, ABSENT),
                (observed(value=3500.0), observed(missing=MissingReason.MISSING_CODE), DEAD, ABSENT),
                (observed(state='2'), observed(state='1'), DEAD, ABSENT),
            ),
        )
        reader = FakeReader(marks=marks)
        timeline = facade(reader, OUTCOME, AGE, INCOME, WORKED).timeline(
            301234, ['household_income', 'adult.a_xyz', 'age', 'old_removed_key']
        )
        expected = load('timeline')
        self.assertEqual({key: expected[key] for key in ('pid', 'waves', 'rows')}, wire_timeline(timeline))
        plans, pid = reader.person_calls[0]
        self.assertEqual(301234, pid)
        self.assertEqual([DEATH_CONCEPT, 'age', 'household_income', 'adult.a_xyz'], [plan.concept for plan in plans])
        self.assertTrue(all(wave.edges is None for plan in plans for wave in plan.waves))

    def test_a_person_without_any_record_is_not_found(self) -> None:
        with self.assertRaises(PersonNotFound):
            facade(FakeReader(), OUTCOME, AGE).timeline(5, [])


class BuildTrajectoryTests(unittest.TestCase):
    def test_fixed_binning_reads_no_values(self) -> None:
        reader = FakeReader({same(binned(1)): 3})
        built = facade(reader, INCOME).trajectory('household_income', Cohort(1, None), Binning.FIXED)
        self.assertEqual([], reader.value_calls)
        self.assertEqual([INCOME_BUCKETS] * 4, [wave.edges for wave in reader.path_calls[0][0].waves])
        self.assertEqual(3, built.size)

    def test_baseline_binning_reads_the_baseline_wave(self) -> None:
        values = {2: {float(value): 1 for value in range(1, 11)}}
        reader = FakeReader({same(binned(1)): 3}, values)
        cohort = Cohort(2, frozenset({1, 2, 3}))
        built = facade(reader, SPENDING).trajectory('household_spending', cohort, None)
        plan, called_cohort, waves = reader.value_calls[0]
        self.assertEqual(((2,), cohort), (waves, called_cohort))
        self.assertTrue(all(wave.edges is None for wave in plan.waves))
        self.assertEqual([(1, 3, 5, 7, 9)] * 4, [wave.edges for wave in reader.path_calls[0][0].waves])
        self.assertEqual((Binning.BASELINE, 'household_spending'), (built.binning, built.concept))

    def test_wave_binning_reads_every_wave(self) -> None:
        reader = FakeReader({same(binned(1)): 3}, {1: {5.0: 2}, 3: {1.0: 1, 2.0: 1}})
        built = facade(reader, INCOME).trajectory('household_income', Cohort(1, None), Binning.WAVE)
        self.assertEqual(WAVES, reader.value_calls[0][2])
        self.assertEqual([(5,), (), (1, 2, 2), ()], [wave.edges for wave in reader.path_calls[0][0].waves])
        self.assertEqual(['q1', 'q2', 'q3', 'q4', 'q5'], [state.key for state in built.space.states[:5]])

    def test_a_category_reads_states_and_rejects_binning(self) -> None:
        reader = FakeReader({same(Observation(True, False, state='1')): 1})
        trajectories = facade(reader, WORKED)
        built = trajectories.trajectory('adult.a_xyz', Cohort(1, None), None)
        self.assertEqual([], reader.value_calls)
        self.assertTrue(all(wave.edges is None for wave in reader.path_calls[0][0].waves))
        self.assertIsNone(built.binning)
        with self.assertRaises(InvalidTrajectory):
            trajectories.trajectory('adult.a_xyz', Cohort(1, None), Binning.WAVE)

    def test_plans_carry_the_death_concept(self) -> None:
        reader = FakeReader({same(Observation(True, False, state='1')): 1})
        facade(reader, WORKED).trajectory('adult.a_xyz', Cohort(1, None), None)
        plan = reader.path_calls[0][0]
        self.assertEqual(list(WAVES), [wave.wave for wave in plan.waves])
        self.assertEqual([DEATH_CONCEPT] * 4, [wave.death.concept for wave in plan.waves])
        self.assertEqual({'household_deceased', 'deceased_this_wave', 'deceased_prior_wave'}, plan.death_states)

    def test_errors(self) -> None:
        trajectories = facade(FakeReader(), INCOME, SPENDING)
        with self.assertRaises(ConceptNotFound):
            trajectories.trajectory('nope', Cohort(1, None), None)
        with self.assertRaises(InvalidTrajectory):
            trajectories.trajectory('household_spending', Cohort(1, None), Binning.FIXED)
        with self.assertRaises(InvalidTrajectory):
            trajectories.trajectory('household_income', Cohort(None, frozenset({1})), None)


class MemberTests(unittest.TestCase):
    def setUp(self) -> None:
        paths: Paths = {same(Observation(True, False, state=f'e{index}')): 10 - index for index in range(10)}
        paths[
            (
                Observation(True, False, state='e0'),
                Observation(True, False, missing=MissingReason.NO_RECORD),
                DEAD,
                ABSENT,
            )
        ] = 1
        self.reader = FakeReader(paths)
        self.trajectories = facade(self.reader, EDUCATION)
        self.built = self.trajectories.trajectory('education', Cohort(1, None), None)

    def selection(self, at: Mapping[int, str], pid: int | None = None) -> Selection:
        self.trajectories.members(self.built, Cohort(1, None), at, pid, None, 0)
        return self.reader.member_calls[-1][2]

    def test_other_missing_deceased_and_no_evidence_conditions(self) -> None:
        self.assertIs(StateKind.OTHER, self.built.space.states[7].kind)
        found = self.selection({1: '*other', 2: '*missing', 3: '*deceased', 4: '*no_evidence'}, pid=9)
        other = frozenset({('state', 'e7'), ('state', 'e8'), ('state', 'e9')})
        missing = frozenset(('missing', reason) for reason in MissingReason)
        self.assertEqual(
            Selection(
                (
                    WaveCondition(1, True, False, other),
                    WaveCondition(2, True, False, missing),
                    WaveCondition(3, True, True, None),
                    WaveCondition(4, False, None, None),
                ),
                9,
            ),
            found,
        )

    def test_no_at_selects_the_whole_cohort(self) -> None:
        self.assertEqual(Selection(()), self.selection({}))

    def test_unknown_key_or_wave_is_rejected(self) -> None:
        for at in ({1: 'e9'}, {5: 'e0'}, {0: '*missing'}):
            with self.assertRaises(InvalidTrajectory):
                self.selection(at)


if __name__ == '__main__':
    unittest.main()
