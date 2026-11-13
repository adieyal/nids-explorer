"""The quality facade with a fake concept-readings port (docs/design/phase7.md §4.3, §4.6)."""

import unittest

from explorer.modules.concepts import ConceptValue, FrozenMap, MissingReason, Source, SurveyModule
from explorer.modules.quality import FlagCount, PersonFlag, QualityFacade, UnknownFlag

SOURCE = Source(SurveyModule.ADULT, 'a_gen', 'reported', frozenset(), FrozenMap(), FrozenMap())


def row(pid: int, wave: int, state: str | None = None, number: float | None = None) -> ConceptValue:
    reason = MissingReason.MISSING_CODE if state is None and number is None else None
    return ConceptValue(pid, wave, number, state, reason, SOURCE)


class FakeReadings:
    def __init__(self, rows: dict[str, list[ConceptValue]]) -> None:
        self.rows = rows
        self.calls: list[tuple[str, int, frozenset[int] | None]] = []

    def values(self, key: str, wave: int, persons: frozenset[int] | None = None) -> tuple[ConceptValue, ...]:
        self.calls.append((key, wave, persons))
        return tuple(value for value in self.rows.get(key, []) if value.wave == wave)


def readings() -> FakeReadings:
    education = [
        row(1, 1, 'grade_5'),
        row(1, 2, 'grade_3'),
        row(2, 1, 'grade_1'),
        row(2, 3, 'no_schooling'),
        row(2, 4, 'no_schooling'),
        row(3, 1, 'grade_2'),
        row(3, 2, 'grade_3'),
        row(4, 1, 'grade_9'),
    ]
    gender = [row(2, 1, 'male'), row(2, 2, 'female'), row(3, 1, 'male'), row(3, 2, 'male')]
    birth = [row(1, 1, number=1970), row(1, 4, number=1975), row(3, 1, number=1980), row(3, 2, number=1981)]
    return FakeReadings({'highest_education': education, 'reported_gender': gender, 'reported_birth_year': birth})


class QualityFacadeTests(unittest.TestCase):
    def setUp(self) -> None:
        self.readings = readings()
        self.quality = QualityFacade.from_ports(readings=self.readings)

    def test_the_index_is_built_once_from_twelve_reads_for_everyone(self) -> None:
        self.quality.counts(None)
        self.quality.people('education_regressed', None, 10, 0)
        self.quality.person(2)
        self.assertEqual(12, len(self.readings.calls))
        self.assertEqual(
            {
                (key, wave)
                for key in ('highest_education', 'reported_gender', 'reported_birth_year')
                for wave in (1, 2, 3, 4)
            },
            {(key, wave) for key, wave, _ in self.readings.calls},
        )
        self.assertTrue(all(persons is None for _, _, persons in self.readings.calls))

    def test_counts_for_everyone_and_within_persons(self) -> None:
        self.assertEqual(
            (
                FlagCount('education_regressed', 2, 3),
                FlagCount('reported_gender_changed', 1, 2),
                FlagCount('birth_year_shifted', 1, 2),
            ),
            self.quality.counts(None),
        )
        self.assertEqual(
            (
                FlagCount('education_regressed', 1, 2),
                FlagCount('reported_gender_changed', 0, 1),
                FlagCount('birth_year_shifted', 1, 2),
            ),
            self.quality.counts(frozenset({1, 3, 4, 99})),
        )

    def test_people_are_paged_in_ascending_pid_order(self) -> None:
        page = self.quality.people('education_regressed', None, 1, 0)
        self.assertEqual((2, ((1, ((1, 2),)),)), (page.total, page.rows))
        page = self.quality.people('education_regressed', None, 1, 1)
        self.assertEqual(((2, ((1, 3), (1, 4))),), page.rows)
        page = self.quality.people('education_regressed', frozenset({2}), 40, 0)
        self.assertEqual((1, ((2, ((1, 3), (1, 4))),)), (page.total, page.rows))

    def test_an_unknown_flag_raises(self) -> None:
        with self.assertRaises(UnknownFlag):
            self.quality.people('nope', None, 40, 0)

    def test_person_lists_raised_flags_only(self) -> None:
        self.assertEqual(
            (
                PersonFlag('education_regressed', 'highest_education', ((1, 3), (1, 4))),
                PersonFlag('reported_gender_changed', 'reported_gender', ((1, 2),)),
            ),
            self.quality.person(2),
        )
        self.assertEqual((), self.quality.person(3))
        self.assertEqual((), self.quality.person(404))


if __name__ == '__main__':
    unittest.main()
