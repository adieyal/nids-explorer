"""Life-event counts through the concept path (docs/design/phase6.md §5.1): the plan of each event concept, executed as
SQL, gives the measured people per wave. A difference is investigated and the design table updated, never this test
loosened."""

import unittest

from explorer.composition import build_concepts, build_distributions, connect
from tests.user_concepts import temp_store_path

# §5.1: people in `yes`, in waves 2, 3 and 4.
EVENT_COUNTS = {
    'event_birth': (1566, 1564, 2389),
    'event_death': (876, 708, 883),
    'event_marriage': (309, 570, 713),
    'event_separation': (238, 262, 307),
    'event_job_gained': (1134, 1942, 2674),
    'event_job_lost': (1686, 1182, 1469),
}
# The school events read `currently_enrolled`, which wave 4 splits over two columns per questionnaire (`skip_null`).
SCHOOL_COUNTS = {'event_school_entry': (164, 308), 'event_school_exit': (1169, 1131)}
READS_PREVIOUS = tuple(key for key in (*EVENT_COUNTS, *SCHOOL_COUNTS) if key != 'event_death')


class EventCountTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection, temp_store_path())
        cls.distributions = build_distributions(cls.connection, cls.concepts)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def counts(self, key: str) -> dict[int, int]:
        (row,) = self.distributions.state_counts((key,), 'yes', None).rows
        return {entry.wave: entry.count for entry in row.waves}

    def test_each_event_has_the_measured_people_per_wave(self) -> None:
        for key, expected in EVENT_COUNTS.items():
            with self.subTest(key):
                found = self.counts(key)
                self.assertEqual([found[wave] for wave in (2, 3, 4)], list(expected))

    def test_school_events_have_the_measured_people_in_waves_2_and_3(self) -> None:
        for key, expected in SCHOOL_COUNTS.items():
            with self.subTest(key):
                found = self.counts(key)
                self.assertEqual([found[wave] for wave in (2, 3)], list(expected))

    def test_events_that_read_the_previous_wave_are_not_collected_in_wave_1(self) -> None:
        for key in READS_PREVIOUS:
            with self.subTest(key):
                self.assertEqual(self.concepts.bound_waves(key), (2, 3, 4))
                self.assertFalse(self.concepts.plan(key, 1).collected)

    def test_death_is_collected_in_wave_1_and_nobody_has_died_yet(self) -> None:
        self.assertEqual(self.concepts.bound_waves('event_death'), (1, 2, 3, 4))
        self.assertEqual(self.counts('event_death')[1], 0)

    def test_the_concept_values_agree_with_the_state_counts(self) -> None:
        for key, wave in (('event_death', 2), ('event_marriage', 3)):
            with self.subTest(key=key, wave=wave):
                values = self.concepts.values(key, wave)
                yes = sum(1 for value in values if value.state == 'yes')
                self.assertEqual(yes, self.counts(key)[wave])
                self.assertEqual(yes, EVENT_COUNTS[key][wave - 2])


if __name__ == '__main__':
    unittest.main()
