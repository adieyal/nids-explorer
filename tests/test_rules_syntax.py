"""Filter syntax: parsing URL filters into predicates, formatting them back, and naming the text that fails."""

import unittest

from explorer.modules.concepts import Concept
from explorer.modules.rules import (
    And,
    FilterSyntaxError,
    FixedWave,
    InRange,
    InStates,
    IsMissing,
    RulesFacade,
    ViewWave,
)

VIEW = ViewWave()


class NoConcepts:
    def get_concept(self, key: str) -> Concept:
        raise AssertionError(f'syntax must not look up concepts ({key})')

    def missing_reasons(self) -> frozenset[str]:
        raise AssertionError('syntax must not look up missing reasons')


class NoPeople:
    def matching_people(self, predicate: object, view_wave: int, plans: object) -> tuple[int, ...]:
        raise AssertionError('syntax must not select people')


RULES = RulesFacade.from_ports(concepts=NoConcepts(), people=NoPeople())


def parse_one(text: str) -> InStates | InRange | IsMissing:
    predicate = RULES.parse_filters([text])
    assert predicate is not None
    (child,) = predicate.children
    assert not isinstance(child, And)
    return child


class ExampleTest(unittest.TestCase):
    def test_plan_example(self) -> None:
        texts = (
            'employment_status:unemployed_strict,unemployed_discouraged',
            'age:13..19',
            'household_income:..<5000@2',
            'marital_status:missing(no_record)',
        )
        expected = And(
            (
                InStates('employment_status', ('unemployed_strict', 'unemployed_discouraged'), VIEW),
                InRange('age', 13, 19, True, VIEW),
                InRange('household_income', None, 5000, False, FixedWave(2)),
                IsMissing('marital_status', ('no_record',), VIEW),
            )
        )
        parsed = RULES.parse_filters(texts)
        self.assertEqual(parsed, expected)
        self.assertEqual(RULES.format_filters(expected), texts)


class ParseTest(unittest.TestCase):
    def test_states(self) -> None:
        self.assertEqual(parse_one('marital_status:married'), InStates('marital_status', ('married',), VIEW))
        self.assertEqual(
            parse_one('highest_education:grade_12,ntc_1@4'),
            InStates('highest_education', ('grade_12', 'ntc_1'), FixedWave(4)),
        )

    def test_ranges(self) -> None:
        cases = {
            'x:13..19': InRange('x', 13, 19, True, VIEW),
            'x:13..<19': InRange('x', 13, 19, False, VIEW),
            'x:..19': InRange('x', None, 19, True, VIEW),
            'x:..<19': InRange('x', None, 19, False, VIEW),
            'x:13..': InRange('x', 13, None, True, VIEW),
            'x:-50000.5..-0.25': InRange('x', -50000.5, -0.25, True, VIEW),
            'x:..<-100@3': InRange('x', None, -100, False, FixedWave(3)),
            'x:1.5..2.5': InRange('x', 1.5, 2.5, True, VIEW),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_one(text), expected)

    def test_missing(self) -> None:
        self.assertEqual(parse_one('x:missing'), IsMissing('x', (), VIEW))
        self.assertEqual(
            parse_one('x:missing(no_record,missing_code)@1'),
            IsMissing('x', ('no_record', 'missing_code'), FixedWave(1)),
        )

    def test_any_wave_number_parses_so_validation_can_report_it(self) -> None:
        self.assertEqual(parse_one('x:a@9'), InStates('x', ('a',), FixedWave(9)))

    def test_no_filters_is_no_predicate(self) -> None:
        self.assertIsNone(RULES.parse_filters([]))


class RoundTripTest(unittest.TestCase):
    def test_text_round_trips_exactly(self) -> None:
        texts = [
            'employment_status:employed',
            'employment_status:unemployed_strict,unemployed_discouraged@1',
            'age:13..19',
            'age:13..<19',
            'age:..19',
            'age:..<19@2',
            'age:13..',
            'net_worth:-1000000..-0.5',
            'net_worth:..<0',
            'household_income:0.01..1234567.89@4',
            'marital_status:missing',
            'marital_status:missing(no_record)',
            'marital_status:missing(no_record,missing_code)@3',
            'x:a@0',
        ]
        for text in texts:
            with self.subTest(text=text):
                parsed = RULES.parse_filters([text])
                assert parsed is not None
                self.assertEqual(RULES.format_filters(parsed), (text,))

    def test_predicates_round_trip_exactly(self) -> None:
        predicate = And(
            (
                InRange('x', 0.1, 1e20, False, VIEW),
                InRange('x', 1e-7, None, True, FixedWave(2)),
                InRange('x', -0.5, 3, True, VIEW),
                InStates('y', ('b', 'a', 'b'), FixedWave(4)),
                IsMissing('z', ('unmapped',), VIEW),
            )
        )
        self.assertEqual(RULES.parse_filters(RULES.format_filters(predicate)), predicate)

    def test_numbers_are_written_canonically(self) -> None:
        cases = {
            'x:13.50..': 'x:13.5..',
            'x:007..': 'x:7..',
            'x:-0..': 'x:0..',
            'x:1.0..2': 'x:1..2',
            'x:a@02': 'x:a@2',
        }
        for text, canonical in cases.items():
            with self.subTest(text=text):
                parsed = RULES.parse_filters([text])
                assert parsed is not None
                self.assertEqual(RULES.format_filters(parsed), (canonical,))

    def test_nested_and_has_no_filter_form(self) -> None:
        with self.assertRaises(ValueError):
            RULES.format_filters(And((And((InStates('x', ('a',), VIEW),)),)))


class ParseErrorTest(unittest.TestCase):
    def assert_error(self, text: str, fragment: str, message: str) -> None:
        with self.assertRaises(FilterSyntaxError) as caught:
            RULES.parse_filters(['employment_status:employed', text])
        self.assertEqual(caught.exception.text, text)
        self.assertEqual(caught.exception.fragment, fragment)
        self.assertEqual(str(caught.exception), f'filter {text!r}: {message}')

    def test_no_colon(self) -> None:
        self.assert_error('age', 'age', "expected '<concept>:<condition>'")
        self.assert_error('', '', "expected '<concept>:<condition>'")

    def test_bad_concept_key(self) -> None:
        self.assert_error('Age:13..19', 'Age', "'Age' is not a concept key")
        self.assert_error(':13..19', '', "'' is not a concept key")
        self.assert_error('net-worth:..0', 'net-worth', "'net-worth' is not a concept key")

    def test_bad_wave(self) -> None:
        self.assert_error('age:13..19@x', 'x', "'x' is not a wave number")
        self.assert_error('age:13..19@', '', "'' is not a wave number")
        self.assert_error('age:13..19@2@3', '2@3', "'2@3' is not a wave number")
        self.assert_error('age:13..19@-1', '-1', "'-1' is not a wave number")

    def test_empty_condition(self) -> None:
        self.assert_error('age:', 'age:', 'the condition is empty')
        self.assert_error('age:@2', 'age:@2', 'the condition is empty')

    def test_unclosed_missing(self) -> None:
        self.assert_error('x:missing(no_record', 'missing(no_record', "'missing(no_record' is missing its closing ')'")

    def test_empty_list_entry(self) -> None:
        self.assert_error('x:a,,b', 'a,,b', "the state list 'a,,b' has an empty entry")
        self.assert_error('x:a,', 'a,', "the state list 'a,' has an empty entry")
        self.assert_error('x:missing()', '', "the missing reason list '' has an empty entry")
        self.assert_error(
            'x:missing(no_record,)', 'no_record,', "the missing reason list 'no_record,' has an empty entry"
        )

    def test_bad_list_key(self) -> None:
        self.assert_error('x:Employed', 'Employed', "'Employed' is not a state key")
        self.assert_error('x:a b', 'a b', "'a b' is not a state key")
        self.assert_error('x:missing(No_record)', 'No_record', "'No_record' is not a missing reason key")

    def test_exclusive_upper_without_a_bound(self) -> None:
        self.assert_error('x:5..<', '5..<', "'5..<' needs an upper bound after '<'")
        self.assert_error('x:..<', '..<', "'..<' needs an upper bound after '<'")

    def test_range_without_bounds(self) -> None:
        self.assert_error('x:..', '..', "'..' needs at least one bound")

    def test_bad_number(self) -> None:
        self.assert_error('x:a..5', 'a', "'a' is not a number")
        self.assert_error('x:1..2..3', '2..3', "'2..3' is not a number")
        self.assert_error('x:1e3..', '1e3', "'1e3' is not a number")
        self.assert_error('x:+5..', '+5', "'+5' is not a number")
        self.assert_error('x:1...5', '.5', "'.5' is not a number")
        self.assert_error('x:5.', '5.', "'5.' is not a state key")
        self.assert_error('x:..<5,000', '5,000', "'5,000' is not a number")


if __name__ == '__main__':
    unittest.main()
