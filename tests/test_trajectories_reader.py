"""The DuckDB trajectory reader against the real nids.duckdb, and legacy parity with `cohorts.cohort_history`.

The precedence rule lives in the trajectories domain; these tests apply it with a small reference function, so the
reader's raw observations are checked on their own (phase3.md §8, adapter row).
"""

from collections import Counter
from collections.abc import Mapping
from typing import ClassVar
import unittest

import duckdb

from explorer.cohorts import EmploymentState, cohort_history, trajectories
from explorer.composition import build_concepts, build_distributions, build_trajectories, connect
from explorer.data import Dataset
from explorer.modules.concepts import ConceptsFacade, MissingReason
from explorer.modules.trajectories import (
    DEATH_CONCEPT,
    DEATH_STATES,
    WAVES,
    Cohort,
    Observation,
    Selection,
    TrajectoriesFacade,
    TrajectoryPlan,
    WaveCondition,
    WavePlan,
)
from explorer.persistence.duckdb.concepts.values import DuckDbConceptValues
from explorer.persistence.duckdb.trajectories.reader import DuckDbTrajectoryReader

INCOME_EDGES = (0.0, 2000.0, 5000.0, 10000.0, 20000.0)
EMPLOYMENT = {
    'employed': EmploymentState.EMPLOYED,
    'unemployed_strict': EmploymentState.UNEMPLOYED,
    'unemployed_discouraged': EmploymentState.UNEMPLOYED,
    'not_economically_active': EmploymentState.INACTIVE,
}
# Known person: interviewed in wave 1, recorded deceased in waves 2-4, with a person_wave row in every wave.
DECEASED_PID = 301052


def legacy_state(observation: Observation) -> EmploymentState:
    """ADR 0005's precedence, with strict and discouraged unemployment summed and `*missing` as not recorded."""
    if not observation.evidence:
        return EmploymentState.NO_EVIDENCE
    if observation.deceased:
        return EmploymentState.DECEASED
    if observation.missing is not None or observation.state is None:
        return EmploymentState.NOT_RECORDED
    return EMPLOYMENT[observation.state]


def matches(condition: WaveCondition, observation: Observation) -> bool:
    if condition.evidence is not None and observation.evidence != condition.evidence:
        return False
    if condition.deceased is not None and observation.deceased != condition.deceased:
        return False
    if condition.readings is None:
        return True
    held = {('state', observation.state), ('bin', observation.bin), ('missing', observation.missing)}
    return bool(held & condition.readings)


class ReaderTests(unittest.TestCase):
    connection: ClassVar[duckdb.DuckDBPyConnection]
    concepts: ClassVar[ConceptsFacade]
    reader: ClassVar[DuckDbTrajectoryReader]

    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection)
        cls.reader = DuckDbTrajectoryReader(cls.connection)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def plan(self, key: str, edges: tuple[float, ...] | None = None) -> TrajectoryPlan:
        waves = tuple(
            WavePlan(wave, self.concepts.plan(key, wave), self.concepts.plan(DEATH_CONCEPT, wave), edges)
            for wave in WAVES
        )
        return TrajectoryPlan(key, waves, DEATH_STATES)

    def test_composition_builds_the_facade(self) -> None:
        distributions = build_distributions(self.connection, self.concepts)
        self.assertIsInstance(build_trajectories(self.connection, self.concepts, distributions), TrajectoriesFacade)

    def test_legacy_employment_parity(self) -> None:
        """Per-wave counts and adjacent transitions match `cohort_history` for wave-1 and wave-2 baselines."""
        for baseline in (1, 2):
            with self.subTest(baseline=baseline), Dataset() as data:
                history = cohort_history(data, baseline)
                legacy = trajectories(history)
                paths = self.reader.paths(self.plan('employment_status'), Cohort(baseline, None))
                self.assertEqual(history.size, sum(paths.values()))
                counts: Counter[tuple[int, EmploymentState]] = Counter()
                transitions: Counter[tuple[int, EmploymentState, EmploymentState]] = Counter()
                for observations, count in paths.items():
                    states = [legacy_state(observation) for observation in observations]
                    for wave, state in zip(WAVES, states, strict=True):
                        counts[(wave, state)] += count
                    for position in range(len(WAVES) - 1):
                        transitions[(WAVES[position], states[position], states[position + 1])] += count
                for snapshot in history.snapshots:
                    expected = {state: snapshot.count(state) for state in EmploymentState}
                    self.assertEqual(expected, {state: counts[(snapshot.wave, state)] for state in EmploymentState})
                self.assertEqual(
                    {(link.from_wave, link.source, link.target): link.count for link in legacy.transitions},
                    dict(+transitions),
                )

    def test_household_concepts_are_read_for_the_person_wave_household(self) -> None:
        row = self.connection.execute(
            'SELECT pid, hhid FROM person_wave WHERE wave = 2 AND hhid IS NOT NULL ORDER BY pid LIMIT 1'
        ).fetchone()
        assert row is not None
        pid, hhid = int(row[0]), int(row[1])
        page = self.reader.members(
            self.plan('household_income'), Cohort(None, frozenset({pid})), Selection((), pid), None, 0
        )
        household = DuckDbConceptValues(self.connection).values(self.concepts.plan('household_income', 2), None)
        expected = next(value for value in household if value.id == hhid)
        observation = page.members[0][1][1]
        self.assertEqual((expected.value, expected.missing_reason), (observation.value, observation.missing))

    def test_bins_count_the_edges_at_or_below_the_value(self) -> None:
        cohort = Cohort(1, None)
        values = self.reader.values(self.plan('household_income'), cohort, WAVES)
        self.assertIn(2000.0, values[1])  # a value equal to an edge goes up
        paths = self.reader.paths(self.plan('household_income', INCOME_EDGES), cohort)
        for position, wave in enumerate(WAVES):
            expected: Counter[int] = Counter()
            for value, count in values[wave].items():
                expected[sum(edge <= value for edge in INCOME_EDGES)] += count
            found: Counter[int] = Counter()
            for observations, count in paths.items():
                observation = observations[position]
                if observation.evidence and not observation.deceased and observation.bin is not None:
                    found[observation.bin] += count
            self.assertEqual(expected, found, wave)

    def test_a_number_without_edges_cannot_give_paths(self) -> None:
        with self.assertRaises(ValueError):
            self.reader.paths(self.plan('household_income'), Cohort(1, None))

    def test_member_totals_equal_the_matching_path_counts(self) -> None:
        cohort = Cohort(2, frozenset(range(301000, 320000)))
        plan = self.plan('household_income', INCOME_EDGES)
        paths = self.reader.paths(plan, cohort)
        selections = (
            Selection((WaveCondition(2, True, False, frozenset({('bin', 2)})),)),
            Selection(
                (
                    WaveCondition(1, True, False, frozenset({('bin', 1), ('bin', 2)})),
                    WaveCondition(3, True, False, frozenset(('missing', reason) for reason in MissingReason)),
                )
            ),
            Selection((WaveCondition(4, True, True, None), WaveCondition(1, False, None, None))),
            Selection((WaveCondition(3, True, False, frozenset()),)),
        )
        for selection in selections:
            with self.subTest(selection=selection):
                expected = sum(
                    count
                    for observations, count in paths.items()
                    if all(matches(c, observations[WAVES.index(c.wave)]) for c in selection.conditions)
                )
                page = self.reader.members(plan, cohort, selection, 5, 2)
                self.assertEqual(expected, page.total)
                self.assertEqual(min(5, max(0, expected - 2)), len(page.members))
                pids = [pid for pid, _ in page.members]
                self.assertEqual(sorted(pids), pids)
                for _, observations in page.members:
                    for condition in selection.conditions:
                        self.assertTrue(matches(condition, observations[WAVES.index(condition.wave)]))

    def test_member_page_for_one_person(self) -> None:
        plan = self.plan('employment_status')
        found = self.reader.members(plan, Cohort(1, None), Selection((), DECEASED_PID), 40, 0)
        self.assertEqual((1, DECEASED_PID), (found.total, found.members[0][0]))
        outside = self.reader.members(plan, Cohort(1, frozenset({1})), Selection((), DECEASED_PID), 40, 0)
        self.assertEqual((0, ()), (outside.total, outside.members))

    def test_person_for_a_known_deceased_person(self) -> None:
        marks = self.reader.person((self.plan('employment_status'), self.plan('age')), DECEASED_PID)
        self.assertEqual((True,) * 4, marks.evidence)
        self.assertIsNotNone(marks.households[0])
        employment, age = marks.observations
        self.assertEqual([False, True, True, True], [observation.deceased for observation in employment])
        self.assertIsNotNone(employment[0].state)
        self.assertIsNotNone(age[0].value)
        with Dataset() as data:
            history = data.db.execute(
                'SELECT wave, ind_outcome FROM person_profile WHERE pid = ? ORDER BY wave', [DECEASED_PID]
            ).fetchall()
        self.assertEqual([False, True, True, True], [int(outcome) in (6, 8, 9) for _, outcome in history])

    def test_person_without_any_record(self) -> None:
        marks = self.reader.person((self.plan('age'),), 1)
        self.assertEqual(((False,) * 4, (None,) * 4), (marks.evidence, marks.households))

    def test_values_count_observed_values_only(self) -> None:
        values: Mapping[int, Mapping[float, int]] = self.reader.values(self.plan('age'), Cohort(1, None), (1, 3))
        self.assertEqual({1, 3}, set(values))
        paths = self.reader.paths(self.plan('age', (0.0,)), Cohort(1, None))
        observed = sum(
            count
            for observations, count in paths.items()
            if observations[2].evidence and not observations[2].deceased and observations[2].missing is None
        )
        self.assertEqual(observed, sum(values[3].values()))


if __name__ == '__main__':
    unittest.main()
