"""The DuckDB trajectory reader against the real nids.duckdb, and parity with the legacy `cohort_history` figures.

The precedence rule lives in the trajectories domain; these tests apply it with a small reference function, so the
reader's raw observations are checked on their own (phase3.md §8, adapter row).
"""

from collections import Counter
from collections.abc import Mapping
from typing import ClassVar
import unittest

import duckdb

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
from tests.user_concepts import temp_store_path

INCOME_EDGES = (0.0, 2000.0, 5000.0, 10000.0, 20000.0)
EMPLOYMENT = {
    'employed': 'employed',
    'unemployed_strict': 'unemployed',
    'unemployed_discouraged': 'unemployed',
    'not_economically_active': 'inactive',
}
STATES = ('employed', 'unemployed', 'inactive', 'deceased', 'not_recorded', 'no_evidence')
# Per-baseline figures of the legacy `explorer.cohorts.cohort_history` (since deleted), captured on 2026-11-13 from
# nids.duckdb: the cohort size, the people in each state per wave, and the people moving between adjacent waves.
LEGACY_SIZE = {1: 31141, 2: 35216}
LEGACY_COUNTS = {
    1: {
        1: {
            'employed': 6003,
            'unemployed': 2811,
            'inactive': 6653,
            'deceased': 0,
            'not_recorded': 15674,
            'no_evidence': 0,
        },
        2: {
            'employed': 4506,
            'unemployed': 2006,
            'inactive': 8166,
            'deceased': 876,
            'not_recorded': 13178,
            'no_evidence': 2409,
        },
        3: {
            'employed': 5839,
            'unemployed': 2924,
            'inactive': 8140,
            'deceased': 1489,
            'not_recorded': 10740,
            'no_evidence': 2009,
        },
        4: {
            'employed': 6889,
            'unemployed': 2353,
            'inactive': 8309,
            'deceased': 2231,
            'not_recorded': 9231,
            'no_evidence': 2128,
        },
    },
    2: {
        1: {
            'employed': 6003,
            'unemployed': 2811,
            'inactive': 6653,
            'deceased': 0,
            'not_recorded': 13265,
            'no_evidence': 6484,
        },
        2: {
            'employed': 5212,
            'unemployed': 2500,
            'inactive': 9764,
            'deceased': 876,
            'not_recorded': 16864,
            'no_evidence': 0,
        },
        3: {
            'employed': 6222,
            'unemployed': 3225,
            'inactive': 8881,
            'deceased': 1584,
            'not_recorded': 15066,
            'no_evidence': 238,
        },
        4: {
            'employed': 7261,
            'unemployed': 2516,
            'inactive': 8836,
            'deceased': 2378,
            'not_recorded': 13996,
            'no_evidence': 229,
        },
    },
}
# (from wave, state in that wave, state in the next wave) -> people
LEGACY_TRANSITIONS = {
    1: {
        (1, 'employed', 'deceased'): 180,
        (1, 'employed', 'employed'): 2509,
        (1, 'employed', 'inactive'): 1246,
        (1, 'employed', 'not_recorded'): 1628,
        (1, 'employed', 'unemployed'): 440,
        (1, 'inactive', 'deceased'): 374,
        (1, 'inactive', 'employed'): 562,
        (1, 'inactive', 'inactive'): 3750,
        (1, 'inactive', 'not_recorded'): 1355,
        (1, 'inactive', 'unemployed'): 612,
        (1, 'not_recorded', 'deceased'): 227,
        (1, 'not_recorded', 'employed'): 863,
        (1, 'not_recorded', 'inactive'): 2237,
        (1, 'not_recorded', 'no_evidence'): 2409,
        (1, 'not_recorded', 'not_recorded'): 9551,
        (1, 'not_recorded', 'unemployed'): 387,
        (1, 'unemployed', 'deceased'): 95,
        (1, 'unemployed', 'employed'): 572,
        (1, 'unemployed', 'inactive'): 933,
        (1, 'unemployed', 'not_recorded'): 644,
        (1, 'unemployed', 'unemployed'): 567,
        (2, 'deceased', 'deceased'): 876,
        (2, 'employed', 'deceased'): 69,
        (2, 'employed', 'employed'): 2802,
        (2, 'employed', 'inactive'): 631,
        (2, 'employed', 'not_recorded'): 570,
        (2, 'employed', 'unemployed'): 434,
        (2, 'inactive', 'deceased'): 282,
        (2, 'inactive', 'employed'): 1162,
        (2, 'inactive', 'inactive'): 4694,
        (2, 'inactive', 'not_recorded'): 750,
        (2, 'inactive', 'unemployed'): 1278,
        (2, 'no_evidence', 'employed'): 86,
        (2, 'no_evidence', 'inactive'): 65,
        (2, 'no_evidence', 'no_evidence'): 1992,
        (2, 'no_evidence', 'not_recorded'): 210,
        (2, 'no_evidence', 'unemployed'): 56,
        (2, 'not_recorded', 'deceased'): 232,
        (2, 'not_recorded', 'employed'): 1182,
        (2, 'not_recorded', 'inactive'): 2144,
        (2, 'not_recorded', 'no_evidence'): 17,
        (2, 'not_recorded', 'not_recorded'): 9006,
        (2, 'not_recorded', 'unemployed'): 597,
        (2, 'unemployed', 'deceased'): 30,
        (2, 'unemployed', 'employed'): 607,
        (2, 'unemployed', 'inactive'): 606,
        (2, 'unemployed', 'not_recorded'): 204,
        (2, 'unemployed', 'unemployed'): 559,
        (3, 'deceased', 'deceased'): 1489,
        (3, 'employed', 'deceased'): 120,
        (3, 'employed', 'employed'): 3823,
        (3, 'employed', 'inactive'): 852,
        (3, 'employed', 'not_recorded'): 597,
        (3, 'employed', 'unemployed'): 447,
        (3, 'inactive', 'deceased'): 400,
        (3, 'inactive', 'employed'): 1350,
        (3, 'inactive', 'inactive'): 4842,
        (3, 'inactive', 'not_recorded'): 565,
        (3, 'inactive', 'unemployed'): 983,
        (3, 'no_evidence', 'employed'): 7,
        (3, 'no_evidence', 'inactive'): 5,
        (3, 'no_evidence', 'no_evidence'): 1978,
        (3, 'no_evidence', 'not_recorded'): 17,
        (3, 'no_evidence', 'unemployed'): 2,
        (3, 'not_recorded', 'deceased'): 128,
        (3, 'not_recorded', 'employed'): 698,
        (3, 'not_recorded', 'inactive'): 1787,
        (3, 'not_recorded', 'no_evidence'): 150,
        (3, 'not_recorded', 'not_recorded'): 7740,
        (3, 'not_recorded', 'unemployed'): 237,
        (3, 'unemployed', 'deceased'): 94,
        (3, 'unemployed', 'employed'): 1011,
        (3, 'unemployed', 'inactive'): 823,
        (3, 'unemployed', 'not_recorded'): 312,
        (3, 'unemployed', 'unemployed'): 684,
    },
    2: {
        (1, 'employed', 'deceased'): 180,
        (1, 'employed', 'employed'): 2509,
        (1, 'employed', 'inactive'): 1246,
        (1, 'employed', 'not_recorded'): 1628,
        (1, 'employed', 'unemployed'): 440,
        (1, 'inactive', 'deceased'): 374,
        (1, 'inactive', 'employed'): 562,
        (1, 'inactive', 'inactive'): 3750,
        (1, 'inactive', 'not_recorded'): 1355,
        (1, 'inactive', 'unemployed'): 612,
        (1, 'no_evidence', 'employed'): 706,
        (1, 'no_evidence', 'inactive'): 1598,
        (1, 'no_evidence', 'not_recorded'): 3686,
        (1, 'no_evidence', 'unemployed'): 494,
        (1, 'not_recorded', 'deceased'): 227,
        (1, 'not_recorded', 'employed'): 863,
        (1, 'not_recorded', 'inactive'): 2237,
        (1, 'not_recorded', 'not_recorded'): 9551,
        (1, 'not_recorded', 'unemployed'): 387,
        (1, 'unemployed', 'deceased'): 95,
        (1, 'unemployed', 'employed'): 572,
        (1, 'unemployed', 'inactive'): 933,
        (1, 'unemployed', 'not_recorded'): 644,
        (1, 'unemployed', 'unemployed'): 567,
        (2, 'deceased', 'deceased'): 876,
        (2, 'employed', 'deceased'): 77,
        (2, 'employed', 'employed'): 3039,
        (2, 'employed', 'inactive'): 685,
        (2, 'employed', 'not_recorded'): 914,
        (2, 'employed', 'unemployed'): 497,
        (2, 'inactive', 'deceased'): 331,
        (2, 'inactive', 'employed'): 1264,
        (2, 'inactive', 'inactive'): 5196,
        (2, 'inactive', 'not_recorded'): 1516,
        (2, 'inactive', 'unemployed'): 1457,
        (2, 'not_recorded', 'deceased'): 260,
        (2, 'not_recorded', 'employed'): 1241,
        (2, 'not_recorded', 'inactive'): 2305,
        (2, 'not_recorded', 'no_evidence'): 238,
        (2, 'not_recorded', 'not_recorded'): 12194,
        (2, 'not_recorded', 'unemployed'): 626,
        (2, 'unemployed', 'deceased'): 40,
        (2, 'unemployed', 'employed'): 678,
        (2, 'unemployed', 'inactive'): 695,
        (2, 'unemployed', 'not_recorded'): 442,
        (2, 'unemployed', 'unemployed'): 645,
        (3, 'deceased', 'deceased'): 1584,
        (3, 'employed', 'deceased'): 123,
        (3, 'employed', 'employed'): 3996,
        (3, 'employed', 'inactive'): 878,
        (3, 'employed', 'not_recorded'): 751,
        (3, 'employed', 'unemployed'): 474,
        (3, 'inactive', 'deceased'): 427,
        (3, 'inactive', 'employed'): 1420,
        (3, 'inactive', 'inactive'): 5103,
        (3, 'inactive', 'not_recorded'): 893,
        (3, 'inactive', 'unemployed'): 1038,
        (3, 'no_evidence', 'employed'): 1,
        (3, 'no_evidence', 'inactive'): 3,
        (3, 'no_evidence', 'no_evidence'): 225,
        (3, 'no_evidence', 'not_recorded'): 6,
        (3, 'no_evidence', 'unemployed'): 3,
        (3, 'not_recorded', 'deceased'): 142,
        (3, 'not_recorded', 'employed'): 774,
        (3, 'not_recorded', 'inactive'): 1975,
        (3, 'not_recorded', 'no_evidence'): 4,
        (3, 'not_recorded', 'not_recorded'): 11898,
        (3, 'not_recorded', 'unemployed'): 273,
        (3, 'unemployed', 'deceased'): 102,
        (3, 'unemployed', 'employed'): 1070,
        (3, 'unemployed', 'inactive'): 877,
        (3, 'unemployed', 'not_recorded'): 448,
        (3, 'unemployed', 'unemployed'): 728,
    },
}
# Known person: interviewed in wave 1, recorded deceased in waves 2-4, with a person_wave row in every wave.
DECEASED_PID = 301052


def legacy_state(observation: Observation) -> str:
    """ADR 0005's precedence, with strict and discouraged unemployment summed and `*missing` as not recorded."""
    if not observation.evidence:
        return 'no_evidence'
    if observation.deceased:
        return 'deceased'
    if observation.missing is not None or observation.state is None:
        return 'not_recorded'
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
        cls.concepts = build_concepts(cls.connection, temp_store_path())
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
        """Per-wave counts and adjacent transitions equal the legacy `cohort_history` figures for wave-1 and wave-2
        baselines, which are fixed numbers."""
        for baseline in (1, 2):
            with self.subTest(baseline=baseline):
                paths = self.reader.paths(self.plan('employment_status'), Cohort(baseline, None))
                self.assertEqual(LEGACY_SIZE[baseline], sum(paths.values()))
                counts: Counter[tuple[int, str]] = Counter()
                transitions: Counter[tuple[int, str, str]] = Counter()
                for observations, count in paths.items():
                    states = [legacy_state(observation) for observation in observations]
                    for wave, state in zip(WAVES, states, strict=True):
                        counts[(wave, state)] += count
                    for position in range(len(WAVES) - 1):
                        transitions[(WAVES[position], states[position], states[position + 1])] += count
                for wave, expected in LEGACY_COUNTS[baseline].items():
                    self.assertEqual(expected, {state: counts[(wave, state)] for state in STATES}, wave)
                self.assertEqual(LEGACY_TRANSITIONS[baseline], dict(+transitions))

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
