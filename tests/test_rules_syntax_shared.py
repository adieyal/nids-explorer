"""Filter syntax cases shared with the frontend codec (frontend/features/filters/syntax.ts).

tests/fixtures/filter_syntax_cases.json is the contract between the two parsers: each valid case's parsed
structure and canonical text, and each invalid case's offending fragment, must match on both sides.
"""

import json
from pathlib import Path
from typing import assert_never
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

CASES = json.loads((Path(__file__).parent / 'fixtures' / 'filter_syntax_cases.json').read_text())

type Structure = dict[str, object]


class NoConcepts:
    def get_concept(self, key: str) -> Concept:
        raise AssertionError(f'syntax must not look up concepts ({key})')

    def missing_reasons(self) -> frozenset[str]:
        raise AssertionError('syntax must not look up missing reasons')


class NoPeople:
    def matching_people(self, predicate: object, view_wave: int, plans: object) -> tuple[int, ...]:
        raise AssertionError('syntax must not select people')


RULES = RulesFacade.from_ports(concepts=NoConcepts(), people=NoPeople())


def parse_filter(text: str) -> InStates | InRange | IsMissing:
    parsed = RULES.parse_filters([text])
    assert parsed is not None
    (child,) = parsed.children
    assert not isinstance(child, And)
    return child


def format_filter(predicate: InStates | InRange | IsMissing) -> str:
    (text,) = RULES.format_filters(And((predicate,)))
    return text


def structure(predicate: InStates | InRange | IsMissing) -> Structure:
    """The predicate in the fixture's shape, which is also the frontend codec's `Filter` type."""
    match predicate.at:
        case ViewWave():
            at: object = 'view'
        case FixedWave(number):
            at = number
        case _:
            assert_never(predicate.at)
    match predicate:
        case InStates(concept, states, _):
            return {'kind': 'in', 'concept': concept, 'states': list(states), 'at': at}
        case InRange(concept, minimum, maximum, upper_inclusive, _):
            return {
                'kind': 'range',
                'concept': concept,
                'minimum': minimum,
                'maximum': maximum,
                'upperInclusive': upper_inclusive,
                'at': at,
            }
        case IsMissing(concept, reasons, _):
            return {'kind': 'missing', 'concept': concept, 'reasons': list(reasons), 'at': at}
        case _:
            assert_never(predicate)


class SharedSyntaxCasesTest(unittest.TestCase):
    def test_valid_cases_parse_to_the_expected_structure(self) -> None:
        for case in CASES['valid']:
            with self.subTest(text=case['text']):
                self.assertEqual(structure(parse_filter(case['text'])), case['filter'])

    def test_valid_cases_format_canonically(self) -> None:
        for case in CASES['valid']:
            with self.subTest(text=case['text']):
                self.assertEqual(format_filter(parse_filter(case['text'])), case['canonical'])

    def test_canonical_text_is_stable(self) -> None:
        for case in CASES['valid']:
            with self.subTest(text=case['canonical']):
                self.assertEqual(format_filter(parse_filter(case['canonical'])), case['canonical'])

    def test_invalid_cases_name_the_offending_fragment(self) -> None:
        for case in CASES['invalid']:
            with self.subTest(text=case['text']):
                with self.assertRaises(FilterSyntaxError) as raised:
                    parse_filter(case['text'])
                self.assertEqual(raised.exception.fragment, case['fragment'])


if __name__ == '__main__':
    unittest.main()
