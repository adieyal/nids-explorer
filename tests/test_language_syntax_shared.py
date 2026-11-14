"""Rule language syntax cases shared with the frontend codec from phase 5 P5-2 (docs/design/phase5.md §10.1).

tests/fixtures/rule_language_cases.json pins, for each text, the parsed tree (as its JSON document), both canonical
texts and, for invalid text, the error span and message.
"""

import json
from pathlib import Path
import unittest

from explorer.modules.language import (
    And,
    Predicate,
    RuleSyntaxError,
    definition_to_document,
    format_compact,
    format_definition,
    format_filters,
    format_readable,
    parse_definition,
    parse_filters,
    parse_rule,
    to_document,
)

CASES = json.loads((Path(__file__).parent / 'fixtures' / 'rule_language_cases.json').read_text())


def compact_texts(predicate: Predicate) -> list[str]:
    return list(format_filters(predicate)) if isinstance(predicate, And) else [format_compact(predicate)]


class ExpressionCasesTest(unittest.TestCase):
    def test_each_text_parses_to_its_document(self) -> None:
        for case in CASES['expressions']:
            with self.subTest(text=case['text']):
                self.assertEqual(json.loads(to_document(parse_rule(case['text']).predicate)), case['predicate'])

    def test_each_tree_formats_to_both_canonical_texts(self) -> None:
        for case in CASES['expressions']:
            with self.subTest(text=case['text']):
                predicate = parse_rule(case['text']).predicate
                self.assertEqual(compact_texts(predicate), case['compact'])
                self.assertEqual(format_readable(predicate), case['readable'])

    def test_both_canonical_texts_parse_back_to_the_tree(self) -> None:
        for case in CASES['expressions']:
            with self.subTest(text=case['text']):
                predicate = parse_rule(case['text']).predicate
                self.assertEqual(parse_rule(case['readable']).predicate, predicate)
                self.assertEqual(parse_rule(format_compact(predicate)).predicate, predicate)
                expected = predicate if isinstance(predicate, And) else And((predicate,))
                self.assertEqual(parse_filters(case['compact']), expected)


class DefinitionCasesTest(unittest.TestCase):
    def test_each_definition_parses_to_its_document(self) -> None:
        for case in CASES['definitions']:
            with self.subTest(text=case['text']):
                definition = parse_definition(case['text']).definition
                self.assertEqual(json.loads(definition_to_document(definition)), case['definition'])

    def test_each_definition_formats_readably_and_parses_back(self) -> None:
        for case in CASES['definitions']:
            with self.subTest(text=case['text']):
                definition = parse_definition(case['text']).definition
                self.assertEqual(format_definition(definition), case['readable'])
                self.assertEqual(parse_definition(case['readable']).definition, definition)


class InvalidCasesTest(unittest.TestCase):
    def test_each_invalid_text_names_its_span_and_message(self) -> None:
        for case in CASES['invalid']:
            with self.subTest(text=case['text']), self.assertRaises(RuleSyntaxError) as caught:
                if case.get('mode') == 'definition':
                    parse_definition(case['text'])
                else:
                    parse_rule(case['text'])
            error = caught.exception
            self.assertEqual((error.start, error.end, error.message), (case['start'], case['end'], case['message']))


if __name__ == '__main__':
    unittest.main()
