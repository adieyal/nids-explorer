"""Compared charts (docs/design/phase4.md §5.2, §5.4): both sides on one axis built from their merged counts."""

import unittest

from explorer.modules.concepts import Binding, Concept, Entity, Kind, MissingReason, State
from explorer.modules.distributions import Reading
from explorer.modules.distributions.domain.charts import compare_crosstab, compare_distribution, crosstab, distribution
from explorer.modules.rules import And, InStates, ViewWave

BINDING = Binding(waves=(1,), sources=(), minimum=None, maximum=None)
AGE = Concept('age', 'Age', Entity.PERSON, Kind.NUMBER, 'years', '', (), (BINDING,), buckets=(0.0, 15.0, 65.0))
HOURS = Concept('hours', 'Hours', Entity.PERSON, Kind.NUMBER, '', '', (), (BINDING,))
GENDER = Concept(
    'gender',
    'Gender',
    Entity.PERSON,
    Kind.CATEGORY,
    '',
    '',
    (State('male', 'Male'), State('female', 'Female'), State('other', 'Other')),
    (BINDING,),
)
CURRENT = And((InStates('gender', ('female',), ViewWave()),))


def number(value: float) -> Reading:
    return Reading(value=value)


def state(key: str) -> Reading:
    return Reading(state=key)


class CompareDistributionTests(unittest.TestCase):
    def test_default_buckets_cover_both_sides(self) -> None:
        low = {number(value): 1 for value in range(1, 11)}
        high = {number(value): 1 for value in range(200, 211)}
        alone = distribution(HOURS, Entity.PERSON, low, None)
        found = compare_distribution(HOURS, Entity.PERSON, low, high, None)
        self.assertNotEqual([bar.category for bar in found.a.bars], [bar.category for bar in alone.bars])
        self.assertEqual(len(found.b.counts), len(found.a.bars))
        self.assertEqual(len(found.b.percents), len(found.a.bars))
        self.assertEqual((found.a.total, sum(bar.count for bar in found.a.bars)), (10, 10))
        self.assertEqual((found.b.total, sum(found.b.counts)), (11, 11))
        self.assertIn(0, [bar.count for bar in found.a.bars])  # side A gains the buckets that hold only B's values
        self.assertIn(0, found.b.counts)
        self.assertEqual((found.a.median, found.b.median), (5.5, 205.0))

    def test_side_counts_equal_single_side_counts_on_the_same_axis(self) -> None:
        a = {number(3): 2, number(20): 5, Reading(missing=MissingReason.NO_RECORD): 1}
        b = {number(70): 4, number(10): 1, Reading(missing=MissingReason.MISSING_CODE): 2}
        found = compare_distribution(AGE, Entity.PERSON, a, b, CURRENT)
        alone_a, alone_b = distribution(AGE, Entity.PERSON, a, CURRENT), distribution(AGE, Entity.PERSON, b, CURRENT)
        self.assertEqual(found.a, alone_a)  # curated buckets: side A is unchanged
        self.assertEqual(found.b.counts, tuple(bar.count for bar in alone_b.bars))
        self.assertEqual(found.b.percents, tuple(bar.percent for bar in alone_b.bars))
        self.assertEqual((found.b.total, found.b.missing, found.b.median), (5, {MissingReason.MISSING_CODE: 2}, 70.0))

    def test_a_state_either_side_holds_has_a_bar_and_drills_from_the_axis(self) -> None:
        found = compare_distribution(GENDER, Entity.PERSON, {state('male'): 3}, {state('female'): 2}, None)
        self.assertEqual([(bar.category.key, bar.count) for bar in found.a.bars], [('male', 3), ('female', 0)])
        self.assertEqual(found.a.bars[1].percent, 0.0)
        self.assertEqual((found.b.counts, found.b.percents), ((0, 2), (0.0, 100.0)))
        self.assertIsNone(found.b.median)
        self.assertEqual(found.a.bars[1].drill, And((InStates('gender', ('female',), ViewWave()),)))

    def test_an_empty_side_has_no_percentages(self) -> None:
        found = compare_distribution(GENDER, Entity.PERSON, {state('male'): 3}, {}, None)
        self.assertEqual((found.b.total, found.b.counts, found.b.percents, found.b.missing), (0, (0,), (None,), {}))


class CompareCrosstabTests(unittest.TestCase):
    def test_rows_and_columns_are_shared_and_cells_align(self) -> None:
        a = {(state('male'), number(20)): 2, (state('male'), number(70)): 1}
        b = {(state('female'), number(5)): 4, (state('female'), Reading(missing=MissingReason.NO_RECORD)): 3}
        found = compare_crosstab(GENDER, AGE, Entity.PERSON, a, b, None)
        self.assertEqual([row.key for row in found.a.rows], ['male', 'female'])
        self.assertEqual([column.label for column in found.a.columns], ['0–14', '15–64', '65+'])
        self.assertEqual([[cell.count for cell in line] for line in found.a.cells], [[0, 2, 1], [0, 0, 0]])
        self.assertEqual([[cell.count for cell in line] for line in found.b.cells], [[0, 0, 0], [4, 0, 0]])
        self.assertEqual([[cell.row_percent for cell in line] for line in found.b.cells], [[None] * 3, [100.0, 0, 0]])
        self.assertEqual((found.b.row_totals, found.b.column_totals), ((0, 4), (4, 0, 0)))
        self.assertEqual((found.b.total, found.b.missing, found.a.total, found.a.missing), (4, 3, 3, 0))
        alone = crosstab(GENDER, AGE, Entity.PERSON, a, None)
        self.assertEqual(found.a.cells[0], alone.cells[0])  # side A's own row is unchanged


if __name__ == '__main__':
    unittest.main()
