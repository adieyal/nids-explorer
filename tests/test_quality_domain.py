"""The data-quality flag tests and index, without the database (docs/design/phase7.md §4.2, §4.6)."""

import unittest

from explorer.modules.concepts import ConceptValue, FrozenMap, MissingReason, Source, SurveyModule
from explorer.modules.quality import FLAGS, Flag, RankDecrease, StateDiffers, ValueDiffers
from explorer.modules.quality.domain.flags import EDUCATION_RANK, offending_pairs
from explorer.modules.quality.domain.index import build_index

SOURCE = Source(SurveyModule.ADULT, 'a_gen', 'reported', frozenset(), FrozenMap(), FrozenMap())
RANK = RankDecrease(EDUCATION_RANK)


def state(key: str, wave: int = 1, pid: int = 1) -> ConceptValue:
    return ConceptValue(pid, wave, None, key, None, SOURCE)


def value(number: float, wave: int = 1, pid: int = 1) -> ConceptValue:
    return ConceptValue(pid, wave, number, None, None, SOURCE)


def missing(wave: int = 1, pid: int = 1) -> ConceptValue:
    return ConceptValue(pid, wave, None, None, MissingReason.MISSING_CODE, SOURCE)


class RankDecreaseTests(unittest.TestCase):
    def test_every_pair_is_checked_not_only_adjacent_ones(self) -> None:
        readings = (state('grade_1'), state('no_schooling'), state('no_schooling'), state('no_schooling'))
        self.assertEqual(((1, 2), (1, 3), (1, 4)), offending_pairs(RANK, readings))

    def test_a_non_adjacent_pair_is_found_across_a_rise(self) -> None:
        readings = (state('grade_5'), state('grade_7'), state('grade_3'), None)
        self.assertEqual(((1, 3), (2, 3)), offending_pairs(RANK, readings))

    def test_a_gap_is_skipped_never_bridged(self) -> None:
        readings = (state('grade_9'), None, missing(), state('grade_8'))
        self.assertEqual(((1, 4),), offending_pairs(RANK, readings))

    def test_missing_and_unranked_readings_are_never_compared(self) -> None:
        readings = (state('grade_12'), state('ntc_1'), state('other'), missing())
        self.assertEqual((), offending_pairs(RANK, readings))
        readings = (state('no_higher_education'), state('grade_3'), None, None)
        self.assertEqual((), offending_pairs(RANK, readings))

    def test_equal_ranks_are_not_a_decrease(self) -> None:
        readings = (state('diploma_with_matric'), state('certificate_with_matric'), state('bachelors'), None)
        self.assertEqual((), offending_pairs(RANK, readings))
        readings = (state('bachelors_and_diploma'), state('bachelors'), state('diploma_with_matric'), None)
        self.assertEqual(((1, 3), (2, 3)), offending_pairs(RANK, readings))

    def test_the_rank_orders_school_then_post_school_levels(self) -> None:
        self.assertLess(EDUCATION_RANK['no_schooling'], EDUCATION_RANK['grade_r'])
        self.assertLess(EDUCATION_RANK['grade_r'], EDUCATION_RANK['grade_1'])
        self.assertLess(EDUCATION_RANK['grade_12'], EDUCATION_RANK['certificate_with_matric'])
        self.assertLess(EDUCATION_RANK['bachelors'], EDUCATION_RANK['honours'])
        self.assertLess(EDUCATION_RANK['honours'], EDUCATION_RANK['higher_degree'])
        for unranked in ('ntc_1', 'ntc_2', 'ntc_3', 'certificate_without_matric', 'diploma_without_matric', 'other'):
            self.assertNotIn(unranked, EDUCATION_RANK)


class StateAndValueTests(unittest.TestCase):
    def test_a_changed_state_flags_each_differing_pair(self) -> None:
        readings = (state('male'), state('male'), state('female'), missing())
        self.assertEqual(((1, 3), (2, 3)), offending_pairs(StateDiffers(), readings))

    def test_the_tolerance_boundary_is_not_flagged(self) -> None:
        test = ValueDiffers(1.0)
        self.assertEqual((), offending_pairs(test, (value(1970), value(1971), value(1970), None)))
        self.assertEqual(((1, 2), (2, 3)), offending_pairs(test, (value(1970), value(1972), value(1970.5), None)))

    def test_missing_values_are_unknown_not_flagged(self) -> None:
        self.assertEqual((), offending_pairs(ValueDiffers(1.0), (value(1970), missing(), None, value(1970))))


class IndexTests(unittest.TestCase):
    def test_flagged_pairs_and_checked_people(self) -> None:
        flags = (Flag('changed', 'Changed', '', '', 'reported', StateDiffers()),)
        readings = {
            'reported': [
                state('male', 1, pid=10),
                state('female', 3, pid=10),  # flagged (1, 3)
                state('male', 1, pid=11),
                state('male', 2, pid=11),  # checked, not flagged
                state('male', 1, pid=12),
                missing(2, pid=12),  # one comparable reading: not checked
            ]
        }
        index = build_index(flags, readings)
        self.assertEqual({10: ((1, 3),)}, dict(index.pairs['changed']))
        self.assertEqual(frozenset({10, 11}), index.checked['changed'])

    def test_a_flag_whose_concept_has_no_readings_checks_nobody(self) -> None:
        index = build_index(FLAGS, {})
        self.assertEqual({flag.key: frozenset() for flag in FLAGS}, dict(index.checked))
        self.assertTrue(all(not pairs for pairs in index.pairs.values()))

    def test_the_catalogue_has_the_three_designed_flags(self) -> None:
        self.assertEqual(
            [
                ('education_regressed', 'highest_education'),
                ('reported_gender_changed', 'reported_gender'),
                ('birth_year_shifted', 'reported_birth_year'),
            ],
            [(flag.key, flag.concept) for flag in FLAGS],
        )
        self.assertTrue(all(flag.rule.count(f'flag {flag.key} ') == 1 for flag in FLAGS))


if __name__ == '__main__':
    unittest.main()
