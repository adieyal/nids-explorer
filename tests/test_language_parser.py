"""The rule parser beyond the shared fixture: spans, sugar names, limits and the `f=` entry point."""

from collections.abc import Iterator
import json
from pathlib import Path
import unittest

from explorer.modules.language import (
    RESERVED,
    And,
    Arithmetic,
    Call,
    Compare,
    Every,
    Exists,
    FilterSyntaxError,
    FixedWave,
    InRange,
    InStates,
    Members,
    Moved,
    Not,
    Number,
    Observed,
    ObservedWave,
    Or,
    Order,
    Predicate,
    PreviousWave,
    Reading,
    Relation,
    Relative,
    RuleSyntaxError,
    Value,
    ViewWave,
    WaveOrder,
    WaveVar,
    format_compact,
    format_readable,
    parse_definition,
    parse_filters,
    parse_rule,
)

CASES = json.loads((Path(__file__).parent / 'fixtures' / 'rule_language_cases.json').read_text())


def node_paths(predicate: Predicate, path: tuple[int, ...] = ()) -> Iterator[tuple[int, ...]]:
    yield path
    match predicate:
        case And(children) | Or(children):
            for index, child in enumerate(children):
                yield from node_paths(child, (*path, index))
        case Not(child) | Exists(_, _, child) | Every(_, _, child):
            yield from node_paths(child, (*path, 0))
        case Compare(left, _, right):
            yield from value_paths(left, (*path, 0))
            yield from value_paths(right, (*path, 1))
        case _:
            return


def value_paths(value: Value, path: tuple[int, ...]) -> Iterator[tuple[int, ...]]:
    yield path
    match value:
        case Arithmetic(_, left, right):
            yield from value_paths(left, (*path, 0))
            yield from value_paths(right, (*path, 1))
        case Call(_, arguments):
            for index, argument in enumerate(arguments):
                yield from value_paths(argument, (*path, index))
        case Members(_, where, of):
            if where is not None:
                yield from node_paths(where, (*path, 0))
            if of is not None:
                yield from value_paths(of, (*path, 0))
        case _:
            return


def spans(text: str) -> dict[tuple[int, ...], str]:
    parsed = parse_rule(text)
    return {path: text[span.start : span.end] for path, span in parsed.spans.items()}


class SpanTest(unittest.TestCase):
    def test_every_node_of_every_fixture_tree_has_a_span(self) -> None:
        for case in CASES['expressions']:
            with self.subTest(text=case['text']):
                parsed = parse_rule(case['text'])
                self.assertEqual(set(parsed.spans), set(node_paths(parsed.predicate)))

    def test_spans_name_the_written_text(self) -> None:
        self.assertEqual(
            spans('gender = female and (age < 18 or age >= 65)'),
            {
                (): 'gender = female and (age < 18 or age >= 65)',
                (0,): 'gender = female',
                (1,): '(age < 18 or age >= 65)',
                (1, 0): 'age < 18',
                (1, 1): 'age >= 65',
            },
        )
        self.assertEqual(
            spans('exists waves a -> b: employment_status@a != employment_status@b'),
            {
                (): 'exists waves a -> b: employment_status@a != employment_status@b',
                (0,): 'employment_status@a != employment_status@b',
                (0, 0): 'employment_status@a',
                (0, 1): 'employment_status@b',
            },
        )
        self.assertEqual(
            spans('round(household_income / household_size, 0) >= 500'),
            {
                (): 'round(household_income / household_size, 0) >= 500',
                (0,): 'round(household_income / household_size, 0)',
                (0, 0): 'household_income / household_size',
                (0, 0, 0): 'household_income',
                (0, 0, 1): 'household_size',
                (0, 1): '0',
                (1,): '500',
            },
        )

    def test_desugared_nodes_take_the_span_of_the_sugar(self) -> None:
        self.assertEqual(spans('x != s'), {(): 'x != s', (0,): 'x != s'})
        self.assertEqual(spans('age > 17'), {(): 'age > 17', (0,): 'age > 17'})
        self.assertEqual(
            spans('employment_status = employed in every wave'),
            {(): 'employment_status = employed in every wave', (0,): 'employment_status = employed'},
        )
        text = 'x = s in 2 consecutive waves'
        self.assertEqual(spans(text), {(): text, (0,): text, (0, 0): 'x = s', (0, 1): 'x = s'})

    def test_spliced_children_keep_their_spans(self) -> None:
        self.assertEqual(
            spans('a:1;(b:1;c:1)|d:1'),
            {(): 'a:1;(b:1;c:1)|d:1', (0,): 'a:1;(b:1;c:1)', (0, 0): 'a:1', (0, 1): 'b:1', (0, 2): 'c:1', (1,): 'd:1'},
        )

    def test_definitions_have_spans_per_group_and_bin(self) -> None:
        text = 'bins age: child = ..<15 older "65+" = 65..'
        parsed = parse_definition(text)
        self.assertEqual(
            {path: text[span.start : span.end] for path, span in parsed.spans.items()},
            {(): text, (0,): 'child = ..<15', (1,): 'older "65+" = 65..'},
        )


class SugarTest(unittest.TestCase):
    def test_fresh_names_skip_variables_used_or_bound(self) -> None:
        self.assertEqual(
            parse_rule('(x@w = s and y = t) in every wave').predicate,
            Every(('w1',), (), And((InStates('x', ('s',), WaveVar('w')), InStates('y', ('t',), WaveVar('w1'))))),
        )
        self.assertEqual(
            parse_rule('(x@w1 = s and y = t) in 2 consecutive waves').predicate,
            Exists(
                ('w2', 'w3'),
                (WaveOrder(WaveVar('w2'), Order.NEXT, WaveVar('w3')),),
                And(
                    (
                        InStates('x', ('s',), WaveVar('w1')),
                        InStates('y', ('t',), WaveVar('w2')),
                        InStates('x', ('s',), WaveVar('w1')),
                        InStates('y', ('t',), WaveVar('w3')),
                    )
                ),
            ),
        )

    def test_outer_variables_in_a_binder_are_references(self) -> None:
        inner = Exists(
            ('b',), (WaveOrder(WaveVar('a'), Order.BEFORE, WaveVar('b')),), InStates('y', ('t',), WaveVar('b'))
        )
        self.assertEqual(
            parse_rule('exists wave a: x@a = s and (exists wave a < b: y@b = t)').predicate,
            Exists(('a',), (), And((InStates('x', ('s',), WaveVar('a')), inner))),
        )

    def test_view_in_a_nested_binder_is_replaced_too(self) -> None:
        self.assertEqual(
            parse_rule('(exists wave view < a: x@a = s) in every wave').predicate,
            Every(
                ('w',),
                (),
                Exists(
                    ('a',), (WaveOrder(WaveVar('w'), Order.BEFORE, WaveVar('a')),), InStates('x', ('s',), WaveVar('a'))
                ),
            ),
        )


class ResolutionTest(unittest.TestCase):
    def test_numbers_right_of_a_reading(self) -> None:
        reading = Reading('x', ViewWave())
        self.assertEqual(parse_rule('x = 3').predicate, InStates('x', ('3',), ViewWave()))
        self.assertEqual(parse_rule('x = -3').predicate, InStates('x', ('-3',), ViewWave()))
        self.assertEqual(parse_rule('x = 3.5').predicate, Compare(reading, Relation.EQUAL, Number(3.5)))
        self.assertEqual(parse_rule('x = (3)').predicate, Compare(reading, Relation.EQUAL, Number(3)))
        self.assertEqual(parse_rule('x >= (3)').predicate, Compare(reading, Relation.AT_LEAST, Number(3)))
        self.assertEqual(parse_rule('x = y@view').predicate, Compare(reading, Relation.EQUAL, Reading('y', ViewWave())))

    def test_comparisons_that_read_like_conditions_format_back_to_comparisons(self) -> None:
        for text in ('x = (3)', 'x >= (3)', 'x != (-2)', 'x = y@view', 'x@1 < (0.5)'):
            with self.subTest(text=text):
                predicate = parse_rule(text).predicate
                self.assertIsInstance(predicate, Compare)
                self.assertEqual(parse_rule(format_readable(predicate)).predicate, predicate)
                self.assertEqual(parse_rule(format_compact(predicate)).predicate, predicate)


class LimitTest(unittest.TestCase):
    def test_quantifiers_count_towards_the_nesting_limit(self) -> None:
        text = ''.join(f'exists wave v{index}: ' for index in range(17)) + 'x@v0 = s'
        with self.assertRaises(RuleSyntaxError) as caught:
            parse_rule(text)
        self.assertIn('nest at most 16 deep', caught.exception.message)

    def test_a_long_rule_parses(self) -> None:
        text = ' and '.join(f'x{index} = s' for index in range(400))
        predicate = parse_rule(text).predicate
        self.assertIsInstance(predicate, And)
        assert isinstance(predicate, And)
        self.assertEqual(len(predicate.children), 400)


class FilterEntryTest(unittest.TestCase):
    def test_a_free_wave_variable_is_refused_in_filters(self) -> None:
        for text, fragment in (('x@q = s', 'q'), ('age:13..19@w2', 'w2'), ('a:1|(b:1;x@a != x@zz)', 'a')):
            with self.subTest(text=text), self.assertRaises(FilterSyntaxError) as caught:
                parse_filters([text])
            self.assertEqual(caught.exception.fragment, fragment)
            self.assertIsInstance(caught.exception, RuleSyntaxError)
        self.assertIsNotNone(parse_filters(['exists waves a<b:x:s@a;x@a!=x@b']))

    def test_readable_and_compact_filters_combine(self) -> None:
        self.assertEqual(
            parse_filters(['gender = female and age >= 18', 'race:african']),
            parse_filters(['gender:female', 'age:18..', 'race:african']),
        )


class RelationalSyntaxTest(unittest.TestCase):
    """docs/design/phase6.md §2.2 beyond the fixture rows."""

    def test_a_relative_prefix_is_split_from_the_concept_key(self) -> None:
        expected = InStates('adult.a_marstt', ('1',), FixedWave(2), of=Relative.MOTHER)
        for text in ('mother.adult.a_marstt:1@2', 'mother.adult.a_marstt@2 = 1'):
            with self.subTest(text=text):
                self.assertEqual(parse_rule(text).predicate, expected)
        self.assertEqual(
            parse_rule('father.age@first < 30').predicate,
            InRange('age', None, 30.0, False, ObservedWave(Observed.FIRST), of=Relative.FATHER),
        )
        self.assertEqual(format_readable(expected), 'mother.adult.a_marstt@2 = 1')

    def test_new_reserved_words(self) -> None:
        for word in ('mother', 'father', 'partner', 'moved', 'resident_overlap', 'household', 'previous'):
            with self.subTest(word=word):
                self.assertIn(word, RESERVED)
                with self.assertRaises(RuleSyntaxError) as caught:
                    parse_rule(f'age > 3 and {word} = 3')
                self.assertEqual(caught.exception.message, f'{word!r} is a reserved word')
                with self.assertRaises(RuleSyntaxError):
                    parse_rule(f'exists wave {word}: age@{word} > 3')

    def test_previous_parses_in_rules_and_definitions(self) -> None:
        self.assertEqual(
            parse_rule('marital_status:married@previous').predicate,
            InStates('marital_status', ('married',), PreviousWave()),
        )
        definition = parse_definition('resident_overlap(household@previous, household) < 0.5').definition
        self.assertEqual(format_compact(definition.predicate), 'resident_overlap(household@previous,household)<0.5')  # type: ignore[union-attr]

    def test_in_every_wave_reaches_household_waves(self) -> None:
        predicate = parse_rule('moved(1, view) in every wave').predicate
        self.assertEqual(predicate, Every(('w',), (), Moved(FixedWave(1), WaveVar('w'))))

    def test_household_wave_errors(self) -> None:
        rows = (
            ('moved(1, first)', 9, 14, "'first' is a reserved word, not a wave variable"),
            ('moved(1, 2.5)', 9, 12, "expected a wave, found '2.5'"),
            (
                'resident_overlap(household)',
                0,
                27,
                'resident_overlap needs two households: resident_overlap(household@a, household@b)',
            ),
            ('resident_overlap(household@last, household)', 27, 31, "'last' is not a household wave"),
        )
        for text, start, end, message in rows:
            with self.subTest(text=text), self.assertRaises(RuleSyntaxError) as caught:
                parse_rule(text)
            self.assertEqual(
                (caught.exception.start, caught.exception.end, caught.exception.message), (start, end, message)
            )


if __name__ == '__main__':
    unittest.main()
