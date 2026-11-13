"""Cohorts domain: names and set algebra."""

import unittest

from explorer.modules.cohorts.domain.names import InvalidName, cohort_name
from explorer.modules.cohorts.domain.sets import SetOperation, combine


class NameTests(unittest.TestCase):
    def test_names_are_trimmed(self) -> None:
        self.assertEqual(cohort_name('  Employed teens \n'), 'Employed teens')

    def test_names_hold_1_to_80_characters(self) -> None:
        self.assertEqual(cohort_name('x' * 80), 'x' * 80)
        self.assertEqual(cohort_name('x'), 'x')
        for bad in ('', '   ', 'x' * 81):
            with self.subTest(bad=bad), self.assertRaises(InvalidName):
                cohort_name(bad)


class CombineTests(unittest.TestCase):
    def test_each_operation_with_overlap(self) -> None:
        a, b = (5, 1, 3), (3, 4, 5)
        self.assertEqual(combine(SetOperation.UNION, a, b), (1, 3, 4, 5))
        self.assertEqual(combine(SetOperation.INTERSECTION, a, b), (3, 5))
        self.assertEqual(combine(SetOperation.DIFFERENCE, a, b), (1,))
        self.assertEqual(combine(SetOperation.DIFFERENCE, b, a), (4,))

    def test_disjoint_inputs(self) -> None:
        self.assertEqual(combine(SetOperation.UNION, (2,), (1,)), (1, 2))
        self.assertEqual(combine(SetOperation.INTERSECTION, (2,), (1,)), ())
        self.assertEqual(combine(SetOperation.DIFFERENCE, (2,), (1,)), (2,))

    def test_empty_inputs(self) -> None:
        for operation in SetOperation:
            with self.subTest(operation=operation):
                self.assertEqual(combine(operation, (), ()), ())
        self.assertEqual(combine(SetOperation.UNION, (), (1,)), (1,))
        self.assertEqual(combine(SetOperation.DIFFERENCE, (1,), ()), (1,))

    def test_duplicates_are_removed(self) -> None:
        self.assertEqual(combine(SetOperation.UNION, (1, 1, 2), (2, 2)), (1, 2))
        self.assertEqual(combine(SetOperation.INTERSECTION, (1, 1, 2), (2, 2)), (2,))
        self.assertEqual(combine(SetOperation.DIFFERENCE, (1, 1, 2), (2,)), (1,))


if __name__ == '__main__':
    unittest.main()
