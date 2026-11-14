"""Search ranking and group order (docs/design/phase7.md §1.2, §1.5)."""

import unittest

from explorer.modules.search.domain.ranking import (
    MatchClass,
    best_class,
    haystack,
    match_class,
    may_match,
    normalise,
    sort_key,
    words,
)
from explorer.modules.search.domain.results import SearchKind, group_order


class MatchClassTests(unittest.TestCase):
    def test_each_class(self) -> None:
        self.assertEqual(match_class('income', 'Income'), MatchClass.EXACT)
        self.assertEqual(match_class('inc', 'Income from 13th cheque'), MatchClass.PREFIX)
        self.assertEqual(match_class('inc', 'Low income households'), MatchClass.WORDS)
        self.assertIsNone(match_class('wage', 'Low income households'))

    def test_a_query_matches_only_at_the_start_of_a_word(self) -> None:
        self.assertEqual(match_class('inc', 'Household income'), MatchClass.WORDS)
        self.assertIsNone(match_class('inc', 'Born since the previous wave'))
        self.assertIsNone(match_class('com', 'Low income households'))

    def test_query_words_match_word_prefixes_in_any_order(self) -> None:
        self.assertEqual(match_class('house inc', 'Monthly household income'), MatchClass.WORDS)
        self.assertEqual(match_class('inc month', 'Monthly household income'), MatchClass.WORDS)
        self.assertIsNone(match_class('inc wage', 'Monthly household income'))

    def test_underscore_and_dot_break_words(self) -> None:
        self.assertEqual(words('household_income'), ('household', 'income'))
        self.assertEqual(words('individual_derived.best_edu'), ('individual', 'derived', 'best', 'edu'))
        self.assertEqual(match_class('inc', 'household_income'), MatchClass.WORDS)
        self.assertEqual(match_class('edu', 'individual_derived.best_edu'), MatchClass.WORDS)

    def test_case_and_whitespace_are_normalised(self) -> None:
        self.assertEqual(normalise('  Low   Income\thouseholds '), 'low income households')
        self.assertEqual(match_class('  LOW  income ', 'Low income households'), MatchClass.PREFIX)
        self.assertEqual(match_class('low income households', ' Low Income  Households'), MatchClass.EXACT)

    def test_an_empty_query_matches_nothing(self) -> None:
        self.assertIsNone(match_class('   ', 'Anything'))

    def test_best_class_is_the_best_over_the_fields(self) -> None:
        self.assertEqual(best_class('inc', ('income_per_capita', 'Household income per resident')), MatchClass.PREFIX)
        self.assertEqual(best_class('inc', ('household_income', 'Monthly household income')), MatchClass.WORDS)
        self.assertIsNone(best_class('wage', ('household_income', 'Monthly household income')))

    def test_may_match_rejects_only_what_cannot_match(self) -> None:
        prepared = haystack(('household_income', 'Monthly household income'))
        for query in ('inc', 'month inc', 'household_income', 'house'):
            self.assertTrue(may_match(query, prepared), query)
            self.assertIsNotNone(best_class(query, ('household_income', 'Monthly household income')), query)
        self.assertFalse(may_match('wage', prepared))
        self.assertFalse(may_match('inc wage', prepared))


class SortTests(unittest.TestCase):
    def test_class_then_four_wave_tie_break_then_length_then_text(self) -> None:
        candidates = [
            ('Born since the previous wave', MatchClass.WORDS, 1),
            ('Died since the previous wave', MatchClass.WORDS, 0),
            ('Monthly household income', MatchClass.WORDS, 0),
            ('Household income per resident', MatchClass.PREFIX, 0),
            ('Bb', MatchClass.WORDS, 0),
            ('Aa', MatchClass.WORDS, 0),
        ]
        ordered = sorted(candidates, key=lambda item: sort_key(item[1], item[2], item[0]))
        self.assertEqual(
            [title for title, _, _ in ordered],
            [
                'Household income per resident',
                'Aa',
                'Bb',
                'Monthly household income',
                'Died since the previous wave',
                'Born since the previous wave',
            ],
        )


class GroupOrderTests(unittest.TestCase):
    def test_digits_empty_and_text(self) -> None:
        self.assertEqual(group_order('4018'), (SearchKind.PERSON, SearchKind.HOUSEHOLD))
        self.assertEqual(group_order(''), (SearchKind.COHORT, SearchKind.VIEW))
        text = (SearchKind.COHORT, SearchKind.VIEW, SearchKind.CONCEPT, SearchKind.VARIABLE)
        self.assertEqual(group_order('inc'), text)
        self.assertEqual(group_order('w1'), text)
        self.assertEqual(group_order('\uff14\uff10'), text)  # full-width digits are text, not IDs


if __name__ == '__main__':
    unittest.main()
