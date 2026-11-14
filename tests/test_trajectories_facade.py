"""The trajectories facade end to end on the real nids.duckdb: the cells a trajectory counts are the people
`members` selects, and a person is a selection of one (docs/design/phase3.md §8, adapter row)."""

from collections import Counter
from collections.abc import Mapping
from typing import ClassVar
import unittest

import duckdb

from explorer.composition import build_concepts, build_distributions, build_trajectories, connect
from explorer.modules.trajectories import Binning, Cohort, TrajectoriesFacade, Trajectory
from tests.user_concepts import temp_store_path

CONCEPTS = (
    ('employment_status', None),  # a category
    ('household_income', Binning.FIXED),  # money in the concept's own buckets
    ('household_income', Binning.WAVE),  # quintiles of each wave, with empty groups
    ('age', Binning.BASELINE),  # quintiles of the baseline wave
    ('highest_education', None),  # a category with more than 8 states, folded into *other
)


class FacadeEndToEndTests(unittest.TestCase):
    connection: ClassVar[duckdb.DuckDBPyConnection]
    facade: ClassVar[TrajectoriesFacade]
    cohort: ClassVar[Cohort]

    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        concepts = build_concepts(cls.connection, temp_store_path())
        cls.facade = build_trajectories(cls.connection, concepts, build_distributions(cls.connection, concepts))
        rows = cls.connection.execute('SELECT pid FROM person_wave WHERE wave = 1 ORDER BY pid LIMIT 1500').fetchall()
        cls.cohort = Cohort(1, frozenset(int(row[0]) for row in rows))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def followed(self, key: str, binning: Binning | None) -> Trajectory:
        return self.facade.trajectory(key, self.cohort, binning)

    def total(self, followed: Trajectory, at: Mapping[int, str]) -> int:
        return self.facade.members(followed, self.cohort, at, None, 0, 0).total

    def test_member_totals_equal_the_matching_path_counts(self) -> None:
        for key, binning in CONCEPTS:
            with self.subTest(concept=key, binning=binning):
                followed = self.followed(key, binning)
                self.assertEqual(len(self.cohort.persons or ()), followed.size)
                keys = [state.key for state in followed.space.states]
                for wave in (1, 2, 4):
                    for index, state in enumerate(keys):
                        expected = sum(count for path, count in followed.paths.items() if path[wave - 1] == index)
                        self.assertEqual(expected, followed.waves[wave - 1].counts[index], (wave, state))
                        self.assertEqual(expected, self.total(followed, {wave: state}), (wave, state))
                for waves in ((1, 3), (2, 4)):
                    tally = Counter[tuple[int, int]]()
                    for path, count in followed.paths.items():
                        tally[path[waves[0] - 1], path[waves[1] - 1]] += count
                    for (first, second), expected in tally.most_common(6):
                        at = {waves[0]: keys[first], waves[1]: keys[second]}
                        self.assertEqual(expected, self.total(followed, at), at)

    def test_a_person_trace_returns_one_and_the_state_path_is_in_the_trajectory(self) -> None:
        followed = self.followed('household_income', Binning.FIXED)
        everyone = self.facade.members(followed, self.cohort, {}, None, None, 0)
        self.assertEqual(followed.size, everyone.total)
        self.assertEqual(followed.size, len(everyone.members))
        pids = [pid for pid, _ in everyone.members]
        self.assertEqual(sorted(pids), pids)
        for pid in (pids[0], pids[len(pids) // 2], pids[-1]):
            traced = self.facade.members(followed, self.cohort, {}, pid, 40, 0)
            self.assertEqual(1, traced.total)
            ((found, _),) = traced.members
            self.assertEqual(pid, found)
            ((_, path),) = self.facade.state_paths(followed, traced)
            self.assertIn(path, followed.paths)
        self.assertEqual(0, self.facade.members(followed, self.cohort, {}, 1, 40, 0).total)

    def test_pages_cover_the_selection_once(self) -> None:
        followed = self.followed('employment_status', None)
        state = followed.space.states[0].key
        total = self.total(followed, {1: state})
        seen: list[int] = []
        for offset in range(0, total, 40):
            page = self.facade.members(followed, self.cohort, {1: state}, None, 40, offset)
            self.assertEqual(total, page.total)
            seen.extend(pid for pid, _ in page.members)
        self.assertEqual(total, len(seen))
        self.assertEqual(sorted(set(seen)), seen)


if __name__ == '__main__':
    unittest.main()
