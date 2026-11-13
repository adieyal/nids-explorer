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
    Not,
    Or,
    Predicate,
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

    def test_nested_and_is_spliced_into_one_filter_per_child(self) -> None:
        a, b, c = (InStates(key, ('a',), VIEW) for key in 'abc')
        self.assertEqual(RULES.format_filters(And((And((a,)),))), ('a:a',))
        self.assertEqual(RULES.format_filters(And((a, And((b, And((c,))))))), ('a:a', 'b:a', 'c:a'))

    def test_empty_compounds_have_no_filter_form(self) -> None:
        a = InStates('a', ('a',), VIEW)
        for predicate in (And((a, Or(()))), And((Not(And(())),))):
            with self.subTest(predicate=predicate), self.assertRaises(ValueError):
                RULES.format_filters(predicate)


A, B, C, D = (InStates(key, ('a',), VIEW) for key in 'abcd')


def parse_expression(text: str) -> Predicate:
    """The predicate of one `f=` value: `parse_filters` splices a top-level AND, so a lone child is the value."""
    parsed = RULES.parse_filters([text])
    assert parsed is not None
    return parsed.children[0] if len(parsed.children) == 1 else parsed


class CompoundTest(unittest.TestCase):
    def test_precedence(self) -> None:
        cases: dict[str, Predicate] = {
            'a:a|b:a;c:a': Or((A, And((B, C)))),
            'a:a;b:a|c:a': Or((And((A, B)), C)),
            '!a:a;b:a': And((Not(A), B)),
            '!a:a|b:a': Or((Not(A), B)),
            'a:a;(b:a|c:a);d:a': And((A, Or((B, C)), D)),
            '!(a:a|b:a);c:a': And((Not(Or((A, B))), C)),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_expression(text), expected)

    def test_normalisation(self) -> None:
        cases: dict[str, Predicate] = {
            '((a:a))': A,
            '(a:a;b:a);c:a': And((A, B, C)),
            'a:a;(b:a;(c:a;d:a))': And((A, B, C, D)),
            '(a:a|b:a)|(c:a|d:a)': Or((A, B, C, D)),
            '((a:a|b:a);c:a)|d:a': Or((And((Or((A, B)), C)), D)),
            '!!a:a': Not(Not(A)),
            '!(!a:a)': Not(Not(A)),
            '(!a:a)': Not(A),
        }
        for text, expected in cases.items():
            with self.subTest(text=text):
                self.assertEqual(parse_expression(text), expected)

    def test_top_level_ands_are_spliced_across_filters(self) -> None:
        parsed = RULES.parse_filters(['a:a;b:a', '(c:a)', 'd:a|a:a'])
        self.assertEqual(parsed, And((A, B, C, Or((D, A)))))

    def test_compound_text_round_trips(self) -> None:
        texts = [
            'a:a|b:a',
            '(a:a;b:a)|c:a',
            'a:a|(b:a;c:a)|d:a',
            '!a:a',
            '!!a:a',
            '!(a:a|b:a)',
            '!(a:a;b:a)',
            '!(!(a:a|b:a)|(c:a;d:a))',
            'x:missing(no_record)|x:missing@2',
            '!x:missing(no_record,missing_code)@3',
        ]
        for text in texts:
            with self.subTest(text=text):
                parsed = RULES.parse_filters([text])
                assert parsed is not None
                self.assertEqual(RULES.format_filters(parsed), (text,))

    def test_formatted_predicates_parse_back_equal(self) -> None:
        predicates: list[And] = [
            And((Or((And((A, B)), Not(C))), D)),
            And((Not(Or((A, Not(And((B, C)))))),)),
            And((Or((A, Or((B, C)))),)),
        ]
        for predicate in predicates:
            with self.subTest(predicate=predicate):
                reparsed = RULES.parse_filters(RULES.format_filters(predicate))
                assert reparsed is not None
                self.assertEqual(RULES.format_filters(reparsed), RULES.format_filters(predicate))
        self.assertEqual(RULES.parse_filters(RULES.format_filters(predicates[0])), predicates[0])
        self.assertEqual(RULES.parse_filters(RULES.format_filters(predicates[1])), predicates[1])

    def test_nesting_at_most_16_deep(self) -> None:
        for depth in range(17):
            groups = '!' * (depth // 2) + '(' * (depth - depth // 2)
            text = groups + 'a:a' + ')' * (depth - depth // 2)
            with self.subTest(text=text):
                self.assertIsNotNone(RULES.parse_filters([text]))
        for text, fragment in (('(' * 17 + 'a:a' + ')' * 17, '('), ('!' * 17 + 'a:a', '!'), ('!' * 16 + '(a:a)', '(')):
            with self.subTest(text=text), self.assertRaises(FilterSyntaxError) as caught:
                RULES.parse_filters([text])
            self.assertEqual(caught.exception.fragment, fragment)


class ParseErrorTest(unittest.TestCase):
    def assert_error(self, text: str, fragment: str, message: str) -> None:
        with self.assertRaises(FilterSyntaxError) as caught:
            RULES.parse_filters(['employment_status:employed', text])
        self.assertEqual(caught.exception.text, text)
        self.assertEqual(caught.exception.fragment, fragment)
        self.assertEqual(str(caught.exception), f'filter {text!r}: {message}')

    def test_no_colon(self) -> None:
        self.assert_error('age', 'age', 'expected a condition, found a reading')
        self.assert_error('', '', 'the rule is empty')

    def test_bad_concept_key(self) -> None:
        self.assert_error('Age:13..19', 'Age', "'Age' is not a concept key")
        self.assert_error(':13..19', '', "'' is not a concept key")
        self.assert_error('net-worth:..0', 'net-worth', "'net-worth' is not a concept key")

    def test_bad_wave(self) -> None:
        self.assert_error('age:13..19@x', 'x', "wave variable 'x' is not bound by exists or every")
        self.assert_error('age:13..19@and', 'and', "'and' is not a wave number")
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
        self.assert_error('x:a b', 'b', "expected 'and', 'or' or the end of the rule, found 'b'")
        self.assert_error('x:missing(No_record)', 'No_record', "'No_record' is not a missing reason key")

    def test_exclusive_upper_without_a_bound(self) -> None:
        self.assert_error('x:5..<', '5..<', "'5..<' needs an upper bound after '<'")
        self.assert_error('x:..<', '..<', "'..<' needs an upper bound after '<'")

    def test_range_without_bounds(self) -> None:
        self.assert_error('x:..', '..', "'..' needs at least one bound")

    def test_a_condition_error_inside_an_expression_names_the_whole_value(self) -> None:
        self.assert_error('a:a|age:13..19@x', 'x', "wave variable 'x' is not bound by exists or every")
        self.assert_error('!(a:a;Age:1..)', 'Age', "'Age' is not a concept key")

    def test_structural_errors(self) -> None:
        self.assert_error('a:a|', '|', "a condition is missing after '|'")
        self.assert_error(';a:a', ';', "a condition is missing before ';'")
        self.assert_error('()', '()', 'the group is empty')
        self.assert_error('((a:a)', '((a:a)', "'((a:a)' has no closing ')'")
        self.assert_error('(', '(', "'(' has no closing ')'")
        self.assert_error(')a:a', ')', "')' has no matching '('")
        self.assert_error('a:a)', ')', "')' has no matching '('")
        self.assert_error('(a:a)(b:a)', '(', "'(' follows a complete condition")
        self.assert_error('gender:a(b', '(', "'(' follows a complete condition")
        self.assert_error('(a:a)b:a;c:a', 'b:a', "expected 'and', 'or' or the end of the rule, found 'b:a'")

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
