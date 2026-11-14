"""Predicate and definition documents of the rule language (docs/design/phase5.md §2.5, §5.4; docs/design/phase6.md
§2.7)."""

import json
from pathlib import Path
import unittest

from explorer.modules import language, rules
from explorer.modules.language import (
    Aggregate,
    Arithmetic,
    Bin,
    Bins,
    Call,
    Compare,
    Every,
    Exists,
    FixedWave,
    Flag,
    Formula,
    Function,
    Group,
    HouseholdAt,
    InStates,
    IsMissing,
    Members,
    Moved,
    Number,
    Observed,
    ObservedWave,
    Operator,
    Order,
    Overlap,
    PredicateDocumentError,
    PreviousWave,
    Reading,
    Recode,
    Relation,
    Relative,
    ViewWave,
    WaveOrder,
    WaveVar,
    definition_from_document,
    definition_to_document,
    from_document,
    to_document,
)

CASES = json.loads((Path(__file__).parent / 'fixtures' / 'rule_language_cases.json').read_text())


class FixtureDocumentTest(unittest.TestCase):
    def test_every_expression_document_round_trips(self) -> None:
        for case in CASES['expressions']:
            with self.subTest(text=case['text']):
                predicate = from_document(json.dumps(case['predicate']))
                self.assertEqual(json.loads(to_document(predicate)), case['predicate'])

    def test_every_definition_document_round_trips(self) -> None:
        for case in CASES['definitions']:
            with self.subTest(text=case['text']):
                definition = definition_from_document(json.dumps(case['definition']))
                self.assertEqual(json.loads(definition_to_document(definition)), case['definition'])

    def test_phase6_documents_round_trip(self) -> None:
        """The phase 6 rows' documents already read and write (P6-4); their texts wait for P6-5."""
        for case in CASES['phase6']['expressions']:
            with self.subTest(text=case['text']):
                predicate = from_document(json.dumps(case['predicate']))
                self.assertEqual(json.loads(to_document(predicate)), case['predicate'])
        for case in CASES['phase6']['definitions']:
            with self.subTest(text=case['text']):
                definition = definition_from_document(json.dumps(case['definition']))
                self.assertEqual(json.loads(definition_to_document(definition)), case['definition'])


class NodeDocumentTest(unittest.TestCase):
    def test_temporal_nodes_and_values_have_their_documented_shape(self) -> None:
        predicate = Exists(
            ('a', 'b'),
            (WaveOrder(WaveVar('a'), Order.NEXT, WaveVar('b')), WaveOrder(ViewWave(), Order.NOT_AFTER, FixedWave(2))),
            Compare(
                Call(
                    Function.ROUND, (Arithmetic(Operator.DIVIDE, Reading('x', WaveVar('b')), Number(2.0)), Number(0.0))
                ),
                Relation.AT_LEAST,
                Members(Aggregate.SUM, None, Reading('y', ObservedWave(Observed.FIRST))),
            ),
        )
        document = to_document(predicate)
        self.assertEqual(
            document,
            '{"kind":"exists","variables":["a","b"],"constraints":[{"left":{"var":"a"},"order":"->","right":{"var":"b"}},'
            '{"left":"view","order":"<=","right":2}],"body":{"kind":"compare","left":{"kind":"call","function":"round",'
            '"arguments":[{"kind":"arithmetic","operator":"/","left":{"kind":"reading","concept":"x","at":{"var":"b"}},'
            '"right":{"kind":"number","value":2.0}},{"kind":"number","value":0.0}]},"relation":">=","right":'
            '{"kind":"members","aggregate":"sum","where":null,"of":{"kind":"reading","concept":"y","at":"first"}}}}',
        )
        self.assertEqual(from_document(document), predicate)
        every = Every(('w',), (), InStates('x', ('a',), ObservedWave(Observed.LAST)))
        self.assertEqual(from_document(to_document(every)), every)
        counted = Compare(Members(Aggregate.COUNT, InStates('x', ('a',), ViewWave()), None), Relation.LESS, Number(3))
        self.assertEqual(from_document(to_document(counted)), counted)

    def test_relational_nodes_have_their_documented_shape(self) -> None:
        """docs/design/phase6.md §2.7: `of` last and only when set, `moved`, `overlap` and `previous`."""
        cases = {
            '{"kind":"in","concept":"employment_status","states":["employed"],"at":2,"of":"mother"}': InStates(
                'employment_status', ('employed',), FixedWave(2), of=Relative.MOTHER
            ),
            '{"kind":"missing","concept":"age","reasons":[],"at":"previous"}': IsMissing('age', (), PreviousWave()),
            '{"kind":"moved","first":{"var":"a"},"second":{"var":"b"}}': Moved(WaveVar('a'), WaveVar('b')),
            '{"kind":"moved","first":"previous","second":"view"}': Moved(PreviousWave(), ViewWave()),
            '{"kind":"compare","left":{"kind":"reading","concept":"age","at":"view","of":"partner"},"relation":">",'
            '"right":{"kind":"overlap","first":{"at":{"var":"a"}},"second":{"at":3}}}': Compare(
                Reading('age', ViewWave(), of=Relative.PARTNER),
                Relation.GREATER,
                Overlap(HouseholdAt(WaveVar('a')), HouseholdAt(FixedWave(3))),
            ),
        }
        for document, node in cases.items():
            with self.subTest(document):
                self.assertEqual(to_document(node), document)
                self.assertEqual(from_document(document), node)

    def test_relational_documents_are_checked(self) -> None:
        cases = {
            'unknown relative': (
                '{"kind":"in","concept":"x","states":[],"at":"view","of":"sister"}',
                "a 'in' predicate's 'of' must be one of mother, father, partner",
            ),
            'moved as a value': (
                '{"kind":"compare","left":{"kind":"moved","first":1,"second":2},"relation":"=",'
                '"right":{"kind":"number","value":1}}',
                "expected a value, found a 'moved' node",
            ),
            'overlap as a predicate': (
                '{"kind":"overlap","first":{"at":1},"second":{"at":2}}',
                "expected a predicate, found a 'overlap' node",
            ),
            'household wave observed': (
                '{"kind":"moved","first":"first","second":2}',
                'household wave must be "view", a wave number, {"var": name} or "previous"',
            ),
            'household without at': (
                '{"kind":"compare","left":{"kind":"overlap","first":1,"second":{"at":2}},"relation":"<",'
                '"right":{"kind":"number","value":1}}',
                "an 'overlap' value's households need exactly 'at'",
            ),
        }
        for name, (text, message) in cases.items():
            with self.subTest(name), self.assertRaises(PredicateDocumentError) as caught:
                from_document(text)
            self.assertIn(message, str(caught.exception))

    def test_a_kind_in_the_wrong_position_is_refused(self) -> None:
        cases = {
            'value as predicate': ('{"kind":"number","value":1}', "expected a predicate, found a 'number' node"),
            'predicate as value': (
                '{"kind":"compare","left":{"kind":"in","concept":"x","states":[],"at":"view"},"relation":"=",'
                '"right":{"kind":"number","value":1}}',
                "expected a value, found a 'in' node",
            ),
            'unknown relation': (
                '{"kind":"compare","left":{"kind":"number","value":1},"relation":"==","right":{"kind":"number","value":1}}',
                "a 'compare' predicate's 'relation' must be one of =, !=, <, <=, >, >=",
            ),
            'unknown function': (
                '{"kind":"compare","left":{"kind":"call","function":"moved","arguments":[]},"relation":"=",'
                '"right":{"kind":"number","value":1}}',
                "a 'call' value's 'function' must be one of min, max, abs, round",
            ),
            'observed wave in a binder': (
                '{"kind":"exists","variables":["a"],"constraints":[{"left":"first","order":"<","right":{"var":"a"}}],'
                '"body":{"kind":"in","concept":"x","states":[],"at":{"var":"a"}}}',
                'wave term must be "view", a wave number or {"var": name}',
            ),
            'variable not a string': (
                '{"kind":"in","concept":"x","states":[],"at":{"var":1}}',
                "a 'in' predicate's 'at' must be",
            ),
            'call document of a future define': (
                '{"kind":"apply","rule":"moved","waves":[1,2]}',
                "unknown predicate kind 'apply'",
            ),
        }
        for name, (text, message) in cases.items():
            with self.subTest(name), self.assertRaises(PredicateDocumentError) as caught:
                from_document(text)
            self.assertIn(message, str(caught.exception))


class DefinitionDocumentTest(unittest.TestCase):
    def test_each_form_round_trips(self) -> None:
        definitions = [
            Formula(Arithmetic(Operator.DIVIDE, Reading('household_income', ViewWave()), Number(3))),
            Flag(InStates('employment_status', ('employed',), FixedWave(2))),
            Recode('marital_status', (Group('partnered', 'Partnered', ('married',)), Group('alone', None, ())), ('x',)),
            Bins('age', (Bin('child', None, None, 15, False), Bin('older', '65+', 65, None, True))),
        ]
        for definition in definitions:
            with self.subTest(definition=definition):
                self.assertEqual(definition_from_document(definition_to_document(definition)), definition)

    def test_malformed_definitions_are_refused(self) -> None:
        cases = [
            'nope',
            '{"kind":"flag"}',
            '{"kind":"formula","expression":{"kind":"in","concept":"x","states":[],"at":"view"}}',
            '{"kind":"recode","concept":"x","groups":[{"key":"a","states":[]}],"drop":[]}',
            '{"kind":"bins","concept":"x","bins":[{"key":"a","label":null,"minimum":"1","maximum":null,'
            '"upperInclusive":true}]}',
            '{"kind":"call","rule":"moved","waves":[]}',
        ]
        for text in cases:
            with self.subTest(text=text), self.assertRaises(PredicateDocumentError):
                definition_from_document(text)


class ReexportTest(unittest.TestCase):
    def test_rules_reexports_the_node_types_it_exported(self) -> None:
        for name in ('And', 'Or', 'Not', 'InStates', 'InRange', 'IsMissing', 'FixedWave', 'ViewWave', 'wave_number'):
            with self.subTest(name=name):
                self.assertIs(getattr(rules, name), getattr(language, name))
        self.assertIs(rules.FilterSyntaxError, language.FilterSyntaxError)
        self.assertIs(rules.PredicateDocumentError, language.PredicateDocumentError)


if __name__ == '__main__':
    unittest.main()
