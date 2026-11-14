"""Integration tests that need P6-6's SQL (docs/design/phase6.md §3.1, §4.1, §4.3, §5.1): `moved`, relation concepts and
`skip_null`. A difference is investigated and the design table updated, never this test loosened."""

from pathlib import Path
import tempfile
import unittest

from explorer.app import create_app
from explorer.composition import build_concepts, build_distributions, connect
from explorer.modules.concepts import MissingReason
from explorer.modules.domains.domain.definitions import Domain, built_in
from tests.user_concepts import temp_store_path

# §4.1: people per state in waves 1–4. A person who is not resident is missing (`no_record`) for every relation, so the
# table gives that row once.
MOTHER = {
    'co_resident': (12261, 15052, 16109, 17537),
    'in_other_household': (9, 1116, 2044, 3271),
    'absent': (7904, 8686, 7852, 8008),
    'deceased': (7898, 6268, 8739, 10799),
}
MOTHER_MISSING = {
    MissingReason.MISSING_CODE: (154, 2963, 2653, 2722),
    MissingReason.NO_RECORD: (2915, 1131, 5339, 10427),
}
PARTNER = {
    'co_resident': (6010, 5443, 5732, 6407),
    'in_other_household': (3, 197, 188, 207),
    'absent': (2823, 1449, 2517, 3471),
    'deceased': (1512, 1026, 1369, 2068),
    'no_partner': (17819, 358, 0, 12524),
}
PARTNER_MISSING = {
    MissingReason.MISSING_CODE: (59, 25612, 27591, 17660),
    MissingReason.NO_RECORD: MOTHER_MISSING[MissingReason.NO_RECORD],
}


class RelationalCountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection, temp_store_path())
        cls.distributions = build_distributions(cls.connection, cls.concepts)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def yes(self, key: str) -> dict[int, int]:
        (row,) = self.distributions.state_counts((key,), 'yes', None).rows
        return {entry.wave: entry.count for entry in row.waves}

    def test_moved_event_has_the_measured_people_per_wave(self) -> None:
        found = self.yes('event_moved_household')
        self.assertEqual([found[wave] for wave in (2, 3, 4)], [2199, 2823, 3583])

    def test_school_events_have_the_measured_people_in_wave_4(self) -> None:
        self.assertEqual(self.yes('event_school_entry')[4], 276)
        self.assertEqual(self.yes('event_school_exit')[4], 1641)

    def test_currently_enrolled_reads_both_wave_4_columns_of_the_adult_questionnaire(self) -> None:
        values = self.concepts.values('currently_enrolled', 4)
        read = {
            column: sum(
                1
                for value in values
                if value.source is not None and value.source.column == column and value.value is not None
            )
            for column in ('a_ed14cur', 'a_ed15cur')
        }
        self.assertEqual(read, {'a_ed14cur': 3113, 'a_ed15cur': 7601})

    def test_relation_concepts_have_the_measured_states_and_missing_values_per_wave(self) -> None:
        cases = (
            ('mother_coresidence', MOTHER, MOTHER_MISSING),
            ('partner_coresidence', PARTNER, PARTNER_MISSING),
        )
        for key, states, missing in cases:
            coverage = self.distributions.coverage(key)
            self.assertEqual([entry.wave for entry in coverage], [1, 2, 3, 4])
            for index, entry in enumerate(coverage):
                with self.subTest(key=key, wave=entry.wave):
                    assert entry.states is not None
                    self.assertEqual({state: count[index] for state, count in states.items()}, dict(entry.states))
                    for reason in (MissingReason.MISSING_CODE, MissingReason.NO_RECORD):
                        self.assertEqual(entry.missing.get(reason, 0), missing.get(reason, (0, 0, 0, 0))[index])

    def test_the_life_events_timeline_shows_a_marriage_in_the_wave_it_happened(self) -> None:
        married = next(value.id for value in self.concepts.values('event_marriage', 3) if value.state == 'yes')
        with tempfile.TemporaryDirectory() as directory:
            client = create_app(Path(directory) / 'cohorts.sqlite').test_client()
            payload = client.get(f'/people/{married}/timeline?domain=life_events').get_json()
        events = built_in(Domain.LIFE_EVENTS).concepts
        rows = {row['concept']: row['cells'] for row in payload['rows']}
        self.assertEqual([key for key in rows if key in events], list(events))
        self.assertEqual(rows['event_marriage'], [{'missing': 'not_collected'}, 'no', 'yes', 'no'])
        self.assertNotEqual(rows['event_death'][0], {'missing': 'not_collected'})


if __name__ == '__main__':
    unittest.main()
