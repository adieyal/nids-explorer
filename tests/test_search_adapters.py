"""The search adapters on the real nids.duckdb, checked against direct SQL (docs/design/phase7.md §1.1, §1.5)."""

from typing import ClassVar
import unittest

import duckdb

from explorer.composition import connect
from explorer.persistence.duckdb.search.ids import DuckDbIdIndex
from explorer.persistence.duckdb.search.variables import DuckDbVariableIndex


class IdIndexTests(unittest.TestCase):
    connection: ClassVar[duckdb.DuckDBPyConnection]
    ids: ClassVar[DuckDbIdIndex]

    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.ids = DuckDbIdIndex(cls.connection)
        cls.ids.warm()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def sql(self, query: str) -> list[tuple[object, ...]]:
        return self.connection.execute(query).fetchall()

    def test_people_by_prefix_ascending(self) -> None:
        people = self.ids.people('3145', 5)
        self.assertEqual(len(people), 5)
        self.assertEqual([person.pid for person in people], sorted(person.pid for person in people))
        self.assertTrue(all(str(person.pid).startswith('3145') for person in people))
        everyone = self.ids.people('3145', 1000)
        self.assertIn(314585, [person.pid for person in everyone])
        expected = self.sql("SELECT pid FROM persons WHERE starts_with(pid::VARCHAR, '3145') ORDER BY pid")
        self.assertEqual([person.pid for person in everyone], [pid for (pid,) in expected])

    def test_a_person_reads_the_latest_gender_code_birth_year_in_range_and_waves(self) -> None:
        (person,) = self.ids.people('401802', 5)
        self.assertEqual((person.pid, person.gender, person.born, person.waves), (401802, 2, 2000, (1, 2, 3, 4)))
        rows = self.sql(
            """SELECT pid, arg_max(best_dob_y, wave) FILTER (WHERE best_dob_y BETWEEN 1880 AND 2016),
                      list(wave ORDER BY wave)
               FROM person_wave WHERE starts_with(pid::VARCHAR, '30') GROUP BY pid ORDER BY pid"""
        )
        found = self.ids.people('30', 100_000)
        self.assertEqual([(entry.pid, entry.born, list(entry.waves)) for entry in found], [tuple(row) for row in rows])

    def test_households_by_prefix_are_all_wave_four(self) -> None:
        households = self.ids.households('4018', 5)
        self.assertEqual([household.hhid for household in households], [401800, 401802, 401803, 401804, 401805])
        self.assertEqual({household.wave for household in households}, {4})
        self.assertEqual(households[0].residents, 3)
        self.assertIsNone(households[3].residents)

    def test_a_six_digit_wave_three_household_resolves_its_wave(self) -> None:
        ((hhid,),) = self.sql('SELECT min(hhid) FROM household_wave WHERE wave = 3')
        assert isinstance(hhid, int)
        (household,) = self.ids.households(str(hhid), 5)
        self.assertEqual((household.wave, household.hhid), (3, hhid))

    def test_prefixes_that_name_no_id(self) -> None:
        self.assertEqual(self.ids.people('0', 5), ())
        self.assertEqual(self.ids.people('4018000', 5), ())
        self.assertEqual(self.ids.households('99', 5), ())


class VariableIndexTests(unittest.TestCase):
    def test_one_entry_per_module_and_column_with_its_waves(self) -> None:
        connection = connect()
        try:
            columns = DuckDbVariableIndex(connection).columns()
            row = connection.execute(
                'SELECT count(*) FROM (SELECT DISTINCT module, variable FROM variable_dictionary)'
            ).fetchone()
        finally:
            connection.close()
        assert row is not None
        keys = [(column.module, column.column) for column in columns]
        self.assertEqual(len(keys), len(set(keys)))
        self.assertEqual(len(keys), row[0])
        pid = {column.module: column.waves for column in columns if column.column == 'pid'}
        self.assertEqual(pid['individual_derived'], (1, 2, 3, 4))
        self.assertEqual(pid['link'], (4,))
        by_key = {(column.module, column.column): column for column in columns}
        self.assertEqual(by_key['link', 'hhid'].waves, (1, 2, 3, 4))  # the link file's w1_hhid ... w4_hhid
        self.assertEqual(by_key['individual_derived', 'bonu'].label, 'Income from other bonuses from main job')


if __name__ == '__main__':
    unittest.main()
