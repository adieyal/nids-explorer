"""Three-valued reference evaluation of predicates over supplied concept values."""

from itertools import product
import unittest

from explorer.modules.concepts import Concept
from explorer.modules.rules import (
    And,
    FixedWave,
    InRange,
    InStates,
    IsMissing,
    Missing,
    Not,
    Or,
    Predicate,
    RulesFacade,
    Truth,
    Value,
    ViewWave,
)

T, F, U = Truth.TRUE, Truth.FALSE, Truth.UNKNOWN
VIEW = ViewWave()


class NoConcepts:
    def get_concept(self, key: str) -> Concept:
        raise AssertionError(f'evaluation must not look up concepts ({key})')

    def missing_reasons(self) -> frozenset[str]:
        raise AssertionError('evaluation must not look up missing reasons')


class NoPeople:
    def matching_people(self, predicate: object, view_wave: int, plans: object) -> tuple[int, ...]:
        raise AssertionError('evaluation must not select people')


RULES = RulesFacade.from_ports(concepts=NoConcepts(), people=NoPeople())


def evaluate(predicate: Predicate, value: Value, wave: int = 2) -> Truth:
    return RULES.evaluate(predicate, wave, {('x', wave): value})


def leaf(key: str) -> Predicate:
    """TRUE, FALSE or UNKNOWN as `key` holds the value `value_for` gives for that truth."""
    return InStates(key, ('yes',), VIEW)


def value_for(truth: Truth) -> Value:
    return {T: 'yes', F: 'no', U: Missing('no_record')}[truth]


def rng(minimum: float | None, maximum: float | None, upper_inclusive: bool = True) -> InRange:
    return InRange('x', minimum, maximum, upper_inclusive, VIEW)


class AndTest(unittest.TestCase):
    def test_kleene_truth_table(self) -> None:
        expected = {
            (T, T): T,
            (T, F): F,
            (T, U): U,
            (F, T): F,
            (F, F): F,
            (F, U): F,
            (U, T): U,
            (U, F): F,
            (U, U): U,
        }
        for (left, right), result in expected.items():
            with self.subTest(left=left, right=right):
                predicate = And((leaf('a'), leaf('b')))
                values = {('a', 1): value_for(left), ('b', 1): value_for(right)}
                self.assertIs(RULES.evaluate(predicate, 1, values), result)

    def test_three_children_any_false_wins_over_unknown(self) -> None:
        for truths in product((T, F, U), repeat=3):
            with self.subTest(truths=truths):
                keys = ('a', 'b', 'c')
                predicate = And(tuple(leaf(key) for key in keys))
                values = {(key, 1): value_for(truth) for truth, key in zip(truths, keys, strict=True)}
                expected = F if F in truths else U if U in truths else T
                self.assertIs(RULES.evaluate(predicate, 1, values), expected)

    def test_single_child_passes_through(self) -> None:
        for truth in (T, F, U):
            with self.subTest(truth=truth):
                self.assertIs(RULES.evaluate(And((leaf('a'),)), 1, {('a', 1): value_for(truth)}), truth)


class OrTest(unittest.TestCase):
    def test_kleene_truth_table(self) -> None:
        expected = {
            (T, T): T,
            (T, F): T,
            (T, U): T,
            (F, T): T,
            (F, F): F,
            (F, U): U,
            (U, T): T,
            (U, F): U,
            (U, U): U,
        }
        for (left, right), result in expected.items():
            with self.subTest(left=left, right=right):
                predicate = Or((leaf('a'), leaf('b')))
                values = {('a', 1): value_for(left), ('b', 1): value_for(right)}
                self.assertIs(RULES.evaluate(predicate, 1, values), result)

    def test_three_children_any_true_wins_over_unknown(self) -> None:
        for truths in product((T, F, U), repeat=3):
            with self.subTest(truths=truths):
                keys = ('a', 'b', 'c')
                predicate = Or(tuple(leaf(key) for key in keys))
                values = {(key, 1): value_for(truth) for truth, key in zip(truths, keys, strict=True)}
                expected = T if T in truths else U if U in truths else F
                self.assertIs(RULES.evaluate(predicate, 1, values), expected)


class NotTest(unittest.TestCase):
    def test_kleene_truth_table(self) -> None:
        for truth, result in ((T, F), (F, T), (U, U)):
            with self.subTest(truth=truth):
                self.assertIs(RULES.evaluate(Not(leaf('a')), 1, {('a', 1): value_for(truth)}), result)

    def test_double_negation_keeps_unknown(self) -> None:
        for truth in (T, F, U):
            with self.subTest(truth=truth):
                self.assertIs(RULES.evaluate(Not(Not(leaf('a'))), 1, {('a', 1): value_for(truth)}), truth)

    def test_not_missing_is_exact(self) -> None:
        predicate = Not(IsMissing('x', ('no_record',), VIEW))
        self.assertIs(evaluate(predicate, Missing('no_record')), F)
        self.assertIs(evaluate(predicate, Missing('unmapped')), T)
        self.assertIs(evaluate(predicate, 'married'), T)

    def test_not_of_a_compound(self) -> None:
        values = {('a', 1): value_for(F), ('b', 1): value_for(U)}
        self.assertIs(RULES.evaluate(Not(And((leaf('a'), leaf('b')))), 1, values), T)
        self.assertIs(RULES.evaluate(Not(Or((leaf('a'), leaf('b')))), 1, values), U)


class InStatesTest(unittest.TestCase):
    predicate = InStates('x', ('employed', 'unemployed_strict'), VIEW)

    def test_observed_state_in_and_out(self) -> None:
        self.assertIs(evaluate(self.predicate, 'employed'), T)
        self.assertIs(evaluate(self.predicate, 'unemployed_strict'), T)
        self.assertIs(evaluate(self.predicate, 'not_economically_active'), F)

    def test_missing_value_is_unknown_for_every_reason(self) -> None:
        for reason in ('not_collected', 'no_record', 'missing_code', 'unmapped'):
            with self.subTest(reason=reason):
                self.assertIs(evaluate(self.predicate, Missing(reason)), U)

    def test_number_value_is_a_caller_error(self) -> None:
        with self.assertRaises(TypeError):
            evaluate(self.predicate, 3.0)


class InRangeTest(unittest.TestCase):
    def test_inclusive_bounds(self) -> None:
        predicate = rng(13, 19)
        for value, expected in ((12.99, F), (13, T), (16, T), (19, T), (19.01, F)):
            with self.subTest(value=value):
                self.assertIs(evaluate(predicate, value), expected)

    def test_exclusive_upper_bound(self) -> None:
        predicate = rng(0, 5000, upper_inclusive=False)
        for value, expected in ((-0.01, F), (0, T), (4999.99, T), (5000, F)):
            with self.subTest(value=value):
                self.assertIs(evaluate(predicate, value), expected)

    def test_open_bounds(self) -> None:
        cases: list[tuple[InRange, float, Truth]] = [
            (rng(None, 19), -1e9, T),
            (rng(None, 19), 19, T),
            (rng(None, 19), 20, F),
            (rng(None, 19, upper_inclusive=False), 19, F),
            (rng(None, 19, upper_inclusive=False), 18.5, T),
            (rng(13, None), 13, T),
            (rng(13, None), 1e12, T),
            (rng(13, None), 12, F),
        ]
        for predicate, value, expected in cases:
            with self.subTest(predicate=predicate, value=value):
                self.assertIs(evaluate(predicate, value), expected)

    def test_negative_values_and_bounds(self) -> None:
        predicate = rng(-50000.5, -100)
        for value, expected in ((-50000.5, T), (-50001, F), (-100, T), (-99.5, F), (0, F)):
            with self.subTest(value=value):
                self.assertIs(evaluate(predicate, value), expected)
        self.assertIs(evaluate(rng(None, 0, upper_inclusive=False), -0.01), T)

    def test_missing_value_is_unknown(self) -> None:
        self.assertIs(evaluate(rng(13, 19), Missing('out_of_range')), U)
        self.assertIs(evaluate(rng(None, None), Missing('no_record')), U)

    def test_state_value_is_a_caller_error(self) -> None:
        with self.assertRaises(TypeError):
            evaluate(rng(13, 19), 'employed')


class IsMissingTest(unittest.TestCase):
    def test_any_reason(self) -> None:
        predicate = IsMissing('x', (), VIEW)
        self.assertIs(evaluate(predicate, Missing('no_record')), T)
        self.assertIs(evaluate(predicate, Missing('not_collected')), T)
        self.assertIs(evaluate(predicate, 'employed'), F)
        self.assertIs(evaluate(predicate, 0.0), F)

    def test_listed_reasons_only(self) -> None:
        predicate = IsMissing('x', ('no_record', 'missing_code'), VIEW)
        self.assertIs(evaluate(predicate, Missing('no_record')), T)
        self.assertIs(evaluate(predicate, Missing('missing_code')), T)
        self.assertIs(evaluate(predicate, Missing('not_collected')), F)
        self.assertIs(evaluate(predicate, 'married'), F)

    def test_never_unknown(self) -> None:
        values: list[Value] = ['employed', 3.0, -1.0, Missing('no_record'), Missing('unmapped')]
        for reasons in ((), ('no_record',)):
            for value in values:
                with self.subTest(reasons=reasons, value=value):
                    self.assertIsNot(evaluate(IsMissing('x', reasons, VIEW), value), U)


MARRIAGES: dict[tuple[str, int], Value] = {('x', 1): 'married', ('x', 3): 'divorced_separated'}


class WaveTest(unittest.TestCase):
    def test_view_wave_reads_the_viewed_wave(self) -> None:
        predicate = InStates('x', ('married',), VIEW)
        self.assertIs(RULES.evaluate(predicate, 1, MARRIAGES), T)
        self.assertIs(RULES.evaluate(predicate, 3, MARRIAGES), F)

    def test_fixed_wave_ignores_the_viewed_wave(self) -> None:
        predicate = InStates('x', ('married',), FixedWave(1))
        self.assertIs(RULES.evaluate(predicate, 3, MARRIAGES), T)

    def test_and_across_waves(self) -> None:
        predicate = And(
            (InStates('x', ('married',), FixedWave(1)), InStates('x', ('divorced_separated',), FixedWave(3)))
        )
        self.assertIs(RULES.evaluate(predicate, 4, MARRIAGES), T)

    def test_unsupplied_value_is_a_caller_error(self) -> None:
        with self.assertRaises(KeyError):
            RULES.evaluate(InStates('x', ('married',), FixedWave(2)), 1, MARRIAGES)


if __name__ == '__main__':
    unittest.main()
