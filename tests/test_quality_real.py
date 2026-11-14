"""The data-quality flags on the real dataset, checked against direct SQL (docs/design/phase7.md §4.1, §4.6)."""

from typing import ClassVar
import unittest

import duckdb

from explorer.composition import build_concepts, build_quality, connect
from explorer.modules.quality import PersonFlag, QualityFacade
from tests.user_concepts import temp_store_path

RANK = (
    'CASE WHEN v = 25 THEN 0 WHEN v BETWEEN 0 AND 12 THEN v + 1 WHEN v IN (18, 19) THEN 14 WHEN v IN (20, 21) THEN 15 '
    'WHEN v = 22 THEN 16 WHEN v = 23 THEN 17 END'
)
EDUCATION = f"""
WITH r AS (SELECT pid, wave, {RANK} AS rank FROM (SELECT pid, wave, best_edu AS v FROM individual_derived))
SELECT count(DISTINCT a.pid) FROM r a JOIN r b ON a.pid = b.pid AND a.wave < b.wave WHERE a.rank > b.rank
"""


def reported(adult: str, child: str, proxy: str) -> str:
    """Each person's reported value per wave: the adult record, else the child record, else the proxy record."""
    return f"""
    SELECT pid, wave, {adult} AS v FROM adult
    UNION ALL SELECT pid, wave, {child} FROM child c
      WHERE NOT EXISTS (SELECT 1 FROM adult a WHERE a.pid = c.pid AND a.wave = c.wave)
    UNION ALL SELECT pid, wave, {proxy} FROM proxy p
      WHERE NOT EXISTS (SELECT 1 FROM adult a WHERE a.pid = p.pid AND a.wave = p.wave)
      AND NOT EXISTS (SELECT 1 FROM child c WHERE c.pid = p.pid AND c.wave = p.wave)"""


GENDER = f"""
WITH u AS ({reported('a_gen', 'c_gen', 'p_gen')})
SELECT count(DISTINCT x.pid) FROM u x JOIN u y ON x.pid = y.pid AND x.wave < y.wave
WHERE x.v IN (1, 2) AND y.v IN (1, 2) AND x.v <> y.v
"""
BIRTH_YEAR = f"""
WITH u AS ({reported('a_dob_y', 'c_dob_y', 'p_dob_y')})
SELECT count(DISTINCT x.pid) FROM u x JOIN u y ON x.pid = y.pid AND x.wave < y.wave
WHERE x.v BETWEEN 1880 AND 2016 AND y.v BETWEEN 1880 AND 2016 AND abs(y.v - x.v) > 1
"""


class RealQualityTests(unittest.TestCase):
    connection: ClassVar[duckdb.DuckDBPyConnection]
    quality: ClassVar[QualityFacade]

    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.quality = build_quality(build_concepts(cls.connection, temp_store_path()))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def count(self, sql: str) -> int:
        row = self.connection.execute(sql).fetchone()
        assert row is not None
        found = row[0]
        assert isinstance(found, int)
        return found

    def test_the_readme_person_is_flagged_for_education_in_three_pairs(self) -> None:
        self.assertEqual(
            (PersonFlag('education_regressed', 'highest_education', ((1, 2), (1, 3), (1, 4))),),
            self.quality.person(314585),
        )

    def test_flagged_totals_for_everyone_match_direct_sql_and_the_design(self) -> None:
        flagged = {count.key: count.flagged for count in self.quality.counts(None)}
        expected = {
            'education_regressed': self.count(EDUCATION),
            'reported_gender_changed': self.count(GENDER),
            'birth_year_shifted': self.count(BIRTH_YEAR),
        }
        self.assertEqual(expected, flagged)
        self.assertEqual(
            {'education_regressed': 4055, 'reported_gender_changed': 20, 'birth_year_shifted': 68}, flagged
        )

    def test_flagged_people_are_checked(self) -> None:
        for count in self.quality.counts(None):
            page = self.quality.people(count.key, None, 100_000, 0)
            self.assertEqual(count.flagged, page.total)
            self.assertLess(count.flagged, count.checked)


if __name__ == '__main__':
    unittest.main()
