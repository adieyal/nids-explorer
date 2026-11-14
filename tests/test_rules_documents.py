"""The JSON document a stored predicate is kept as: compact, ordered, and refusing anything that is not a predicate."""

import unittest

from explorer.modules.concepts import Concept
from explorer.modules.rules import (
    And,
    FixedWave,
    InRange,
    InStates,
    IsMissing,
    Not,
    Or,
    PredicateDocumentError,
    RulesFacade,
    ViewWave,
)


class NoConcepts:
    def get_concept(self, key: str) -> Concept:
        raise AssertionError(f'documents must not look up concepts ({key})')

    def missing_reasons(self) -> frozenset[str]:
        raise AssertionError('documents must not look up missing reasons')


class NoPeople:
    def matching_people(self, predicate: object, view_wave: int, plans: object) -> tuple[int, ...]:
        raise AssertionError('documents must not select people')


RULES = RulesFacade.from_ports(concepts=NoConcepts(), people=NoPeople())

PREDICATE = And(
    (
        Or(
            (
                InStates('gender', ('female',), ViewWave()),
                Not(IsMissing('marital_status', ('no_record',), FixedWave(2))),
            )
        ),
        InRange('age', 13.5, None, False, FixedWave(3)),
        Or(()),
    )
)


class DocumentTest(unittest.TestCase):
    def test_compact_json_with_keys_in_order(self) -> None:
        self.assertEqual(
            RULES.to_document(PREDICATE),
            '{"kind":"and","children":[{"kind":"or","children":['
            '{"kind":"in","concept":"gender","states":["female"],"at":"view"},'
            '{"kind":"not","child":{"kind":"missing","concept":"marital_status","reasons":["no_record"],"at":2}}]},'
            '{"kind":"range","concept":"age","minimum":13.5,"maximum":null,"upperInclusive":false,"at":3},'
            '{"kind":"or","children":[]}]}',
        )

    def test_round_trip(self) -> None:
        self.assertEqual(RULES.from_document(RULES.to_document(PREDICATE)), PREDICATE)

    def test_integer_bounds_read_as_numbers(self) -> None:
        document = '{"kind":"range","concept":"age","minimum":13,"maximum":19,"upperInclusive":true,"at":"view"}'
        self.assertEqual(RULES.from_document(document), InRange('age', 13, 19, True, ViewWave()))

    def test_malformed_documents_are_refused(self) -> None:
        cases = {
            'not JSON': ('{"kind":', 'not JSON'),
            'not an object': ('["in"]', 'expected a predicate object'),
            'no kind': ('{"concept":"gender"}', 'unknown predicate kind None'),
            'unknown kind': ('{"kind":"xor","children":[]}', "unknown predicate kind 'xor'"),
            'missing field': (
                '{"kind":"in","concept":"gender","at":"view"}',
                "a 'in' predicate needs 'states'",
            ),
            'unknown field': (
                '{"kind":"not","child":{"kind":"missing","concept":"x","reasons":[],"at":1},"note":1}',
                "a 'not' predicate has no field 'note'",
            ),
            'children not a list': ('{"kind":"or","children":{}}', "a 'or' predicate's 'children' must be a list"),
            'child not an object': ('{"kind":"not","child":"x:a"}', 'expected a predicate object'),
            'concept not a string': (
                '{"kind":"in","concept":1,"states":["a"],"at":"view"}',
                "a 'in' predicate's 'concept' must be a string",
            ),
            'state not a string': (
                '{"kind":"in","concept":"x","states":[1],"at":"view"}',
                "a 'in' predicate's 'states' must be a list of strings",
            ),
            'bound a string': (
                '{"kind":"range","concept":"x","minimum":"1","maximum":null,"upperInclusive":true,"at":"view"}',
                "a 'range' predicate's 'minimum' must be a number or null",
            ),
            'bound a boolean': (
                '{"kind":"range","concept":"x","minimum":null,"maximum":true,"upperInclusive":true,"at":"view"}',
                "a 'range' predicate's 'maximum' must be a number or null",
            ),
            'inclusive not a boolean': (
                '{"kind":"range","concept":"x","minimum":1,"maximum":null,"upperInclusive":1,"at":"view"}',
                "a 'range' predicate's 'upperInclusive' must be true or false",
            ),
            'wave a word': (
                '{"kind":"missing","concept":"x","reasons":[],"at":"never"}',
                (
                    'a \'missing\' predicate\'s \'at\' must be "view", a wave number, {"var": name}, "first", '
                    '"last" or "previous"'
                ),
            ),
            'wave a boolean': (
                '{"kind":"missing","concept":"x","reasons":[],"at":true}',
                (
                    'a \'missing\' predicate\'s \'at\' must be "view", a wave number, {"var": name}, "first", '
                    '"last" or "previous"'
                ),
            ),
            'nested error': (
                '{"kind":"and","children":[{"kind":"or","children":[{"kind":"in"}]}]}',
                "a 'in' predicate needs 'concept'",
            ),
        }
        for name, (text, message) in cases.items():
            with self.subTest(name), self.assertRaises(PredicateDocumentError) as caught:
                RULES.from_document(text)
            self.assertIn(message, str(caught.exception))
            self.assertIsInstance(caught.exception, ValueError)


if __name__ == '__main__':
    unittest.main()
