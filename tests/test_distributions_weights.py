"""Weights in the distributions domain and use cases, against a fake port (docs/design/phase7.md §2.4, §2.7).

Weights act as frequencies, so with one unit per count every statistic must equal what counting units one by one gave:
the `legacy_*` functions below are the unweighted algorithms as they were before weights, kept as the oracle.
"""

from collections.abc import Mapping
from dataclasses import replace
import random
import unittest

from explorer.modules.concepts import (
    DERIVED_GROUP,
    Binding,
    Concept,
    ConceptNotFound,
    Entity,
    Kind,
    MissingReason,
    State,
    Tally,
    WeightKind,
    WeightPlan,
)
from explorer.modules.concepts import ValuePlan as Plan
from explorer.modules.distributions import (
    DistributionsFacade,
    Reading,
    WeightedCounts,
    WeightedGroup,
    WeightedTally,
    Weighting,
    WeightsUnavailable,
)
from explorer.modules.distributions.domain.charts import (
    compare_distribution,
    crosstab,
    distribution,
    weighted_compare_distribution,
    weighted_crosstab,
    weighted_distribution,
)
from explorer.modules.distributions.domain.statistics import (
    category_shares,
    median,
    numeric_position,
    quantile,
    same_percent,
)

BINDING = Binding(waves=(2,), sources=(), minimum=None, maximum=None)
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
MARRIED = Concept(
    'married',
    'Married',
    Entity.PERSON,
    Kind.CATEGORY,
    '',
    '',
    (State('yes', 'Yes'), State('no', 'No')),
    (BINDING,),
)
WEIGHT_VALUE = Plan('household_weight', 2, Entity.HOUSEHOLD, Kind.NUMBER, (), None, None)
CROSS_SECTIONAL = WeightPlan(WeightKind.CROSS_SECTIONAL, 2, WEIGHT_VALUE, True)
WEIGHTING = Weighting(WeightKind.CROSS_SECTIONAL, 'household_weight', 2, 5, 1, 40)


def legacy_median(counts: Mapping[float, int]) -> float | None:
    count = sum(counts.values())
    if not count:
        return None
    wanted = (count // 2,) if count % 2 else (count // 2 - 1, count // 2)
    found: list[float] = []
    seen = 0
    for value in sorted(counts):
        seen += counts[value]
        while len(found) < len(wanted) and wanted[len(found)] < seen:
            found.append(value)
    return found[0] if len(found) == 1 else (found[0] + found[1]) / 2


def legacy_quantile(counts: Mapping[float, int], share: float) -> float | None:
    count = sum(counts.values())
    if not count:
        return None
    position = (count - 1) * share
    lower = int(position)
    wanted = (lower, min(lower + 1, count - 1))
    found: list[float] = []
    seen = 0
    for value in sorted(counts):
        seen += counts[value]
        while len(found) < len(wanted) and wanted[len(found)] < seen:
            found.append(value)
    return found[0] + (position - lower) * (found[1] - found[0])


def legacy_position(counts: Mapping[float, int], current: float) -> tuple[int, float, int, int, int]:
    count = sum(counts.values())
    below = sum(number for value, number in counts.items() if value < current)
    equal = counts.get(current, 0)
    return count, 100 * (below + equal / 2) / count, below, equal, count - below - equal


def legacy_shares(counts: Mapping[float, int], current: float | None) -> list[tuple[float | None, int, float, bool]]:
    total = sum(counts.values())
    ranked = sorted(counts, key=lambda value: counts[value], reverse=True)
    selected = ranked[:4]
    if current is not None and current in counts and current not in selected:
        selected.append(current)
    shares: list[tuple[float | None, int, float, bool]] = [
        (value, counts[value], 100 * counts[value] / total, value == current) for value in selected
    ]
    rest = total - sum(share[1] for share in shares)
    if rest:
        shares.append((None, rest, 100 * rest / total, False))
    return shares


def count_maps() -> list[dict[float, int]]:
    generator = random.Random(20261114)
    maps = [{5.0: 1}, {1.0: 2, 2.0: 2}, {1.0: 1, 2.0: 1, 3.0: 1, 4.0: 1}, {3.0: 3, 9.0: 1, 4.0: 2}]
    for _ in range(300):
        values = generator.sample(range(0, 60), generator.randint(1, 12))
        maps.append({float(value): generator.randint(1, 9) for value in values})
    return maps


class UnitWeightTests(unittest.TestCase):
    """With one unit per count, weights give exactly the unweighted results."""

    def test_median_and_quantiles_equal_the_unweighted_ones(self) -> None:
        for counts in count_maps():
            as_weights = {value: float(count) for value, count in counts.items()}
            self.assertEqual(median(counts), legacy_median(counts), counts)
            self.assertEqual(median(as_weights), legacy_median(counts), counts)
            for share in (0, 0.01, 0.25, 0.5, 0.75, 0.99, 1):
                self.assertEqual(quantile(counts, share), legacy_quantile(counts, share), (counts, share))
                self.assertEqual(quantile(as_weights, share), legacy_quantile(counts, share), (counts, share))

    def test_numeric_position_equals_the_unweighted_one(self) -> None:
        for counts in count_maps():
            for current in (min(counts), max(counts), sum(counts) % 60 + 0.5, next(iter(counts))):
                found = numeric_position({value: float(count) for value, count in counts.items()}, current)
                self.assertEqual(
                    (found.count, found.percentile, found.below, found.equal, found.above),
                    legacy_position(counts, current),
                    (counts, current),
                )
                self.assertEqual(found, numeric_position(counts, current))

    def test_category_shares_equal_the_unweighted_ones(self) -> None:
        for counts in count_maps():
            for current in (None, next(iter(counts)), 999.0):
                shares = category_shares({value: float(count) for value, count in counts.items()}, current)
                self.assertEqual(
                    [(share.value, share.count, share.percent, share.current) for share in shares],
                    legacy_shares(counts, current),
                    (counts, current),
                )
                self.assertTrue(all(isinstance(share.count, int) and share.n is None for share in shares))
                total = sum(counts.values())
                self.assertEqual(
                    same_percent(counts, current),
                    100 * counts.get(current, 0) / total
                    if current in counts
                    else (0.0 if current is not None else None),
                )

    def test_unit_tallies_give_the_unweighted_charts_apart_from_their_n(self) -> None:
        counts = {
            Reading(value=2.0): 3,
            Reading(value=14.0): 2,
            Reading(value=70.0): 5,
            Reading(missing=MissingReason.NO_RECORD): 4,
        }
        tallies = {reading: Tally(count, float(count)) for reading, count in counts.items()}
        plain = distribution(AGE, Entity.PERSON, counts, None)
        weighted = weighted_distribution(AGE, Entity.PERSON, tallies, WEIGHTING, None)
        self.assertEqual(
            replace(
                weighted,
                n=None,
                missing_n=None,
                weighting=None,
                bars=tuple(replace(bar, n=None) for bar in weighted.bars),
            ),
            plain,
        )
        self.assertEqual((plain.n, plain.missing_n, plain.weighting), (None, None, None))
        self.assertTrue(all(bar.n is None for bar in plain.bars))


class WeightedStatisticsTests(unittest.TestCase):
    def test_the_median_is_the_value_whose_cumulative_weight_crosses_half(self) -> None:
        self.assertEqual(median({1.0: 1.5, 2.0: 2.5, 3.0: 1.0}), 2.0)  # 1.5, then 4.0 of 5.0: crosses 2.5 at 2
        self.assertEqual(median({1.0: 4.0, 2.0: 0.5, 3.0: 0.5}), 1.0)

    def test_the_median_is_the_mean_with_the_next_value_when_the_cumulative_weight_is_exactly_half(self) -> None:
        self.assertEqual(median({10.0: 1.5, 20.0: 0.5, 30.0: 1.0}), 15.0)  # 1.5 of 3.0 at 10
        self.assertEqual(median({1.0: 2.0, 2.0: 2.0}), 1.5)

    def test_quartiles_put_positions_on_the_cumulative_weight_axis(self) -> None:
        weights = {10.0: 3.0, 20.0: 1.0}  # as 10, 10, 10, 20
        self.assertEqual(quantile(weights, 0.25), 10.0)
        self.assertEqual(quantile(weights, 0.75), 12.5)
        self.assertEqual(quantile({1.0: 1.5, 2.0: 1.5}, 0.5), 1.0)  # position 1.0 lies in the span [0, 1.5)

    def test_weights_that_are_whole_numbers_act_as_repeated_values(self) -> None:
        weights = {3.0: 4.0, 8.0: 2.0, 20.0: 7.0}
        expanded = {value: int(weight) for value, weight in weights.items()}
        for share in (0.25, 0.5, 0.75):
            self.assertEqual(quantile(weights, share), legacy_quantile(expanded, share))
        self.assertEqual(median(weights), legacy_median(expanded))

    def test_percentile_position_counts_weight_below_and_half_the_weight_equal(self) -> None:
        found = numeric_position({1.0: 2.4, 2.0: 5.0, 3.0: 2.6}, 2.0)
        self.assertEqual((found.count, found.below, found.equal, found.above), (10, 2, 5, 3))
        self.assertEqual(found.percentile, 100 * (2.4 + 2.5) / 10)  # from the unrounded sums
        self.assertEqual(found.median, 2.0)

    def test_category_shares_use_weight_sums_and_carry_their_units(self) -> None:
        weights = {1.0: 400.4, 2.0: 300.2, 3.0: 100.1, 4.0: 100.1, 5.0: 60.6, 6.0: 38.6}
        units = {1.0: 40, 2.0: 30, 3.0: 10, 4.0: 11, 5.0: 6, 6.0: 4}
        shares = category_shares(weights, 5.0, units)
        total = sum(weights.values())
        self.assertEqual([share.value for share in shares], [1.0, 2.0, 3.0, 4.0, 5.0, None])
        self.assertEqual([share.count for share in shares], [400, 300, 100, 100, 61, 39])
        self.assertEqual([share.n for share in shares], [40, 30, 10, 11, 6, 4])
        self.assertEqual(shares[0].percent, 100 * 400.4 / total)
        self.assertEqual(shares[-1].percent, 100 * 38.6 / total)  # the rest is the weight left over, unrounded
        self.assertEqual(same_percent(weights, 2.0), 100 * 300.2 / total)

    def test_an_empty_or_weightless_group_has_no_median_and_no_position(self) -> None:
        self.assertIsNone(median({}))
        self.assertIsNone(quantile({}, 0.5))
        self.assertEqual(numeric_position({}, 3.0).percentile, None)
        self.assertIsNone(same_percent({1.0: 0.0}, 1.0))


class WeightedChartTests(unittest.TestCase):
    def test_a_category_distribution_counts_weight_sums_with_their_units(self) -> None:
        tallies = {
            Reading(state='male'): Tally(2, 30.4),
            Reading(state='female'): Tally(3, 9.6),
            Reading(missing=MissingReason.NO_RECORD): Tally(1, 5.2),
        }
        chart = weighted_distribution(GENDER, Entity.PERSON, tallies, WEIGHTING, None)
        self.assertEqual(
            [(bar.category.key, bar.count, bar.n, bar.percent) for bar in chart.bars],
            [('male', 30, 2, 76.0), ('female', 10, 3, 24.0)],
        )
        self.assertEqual((chart.total, chart.n), (40, 5))
        self.assertEqual(
            (dict(chart.missing), dict(chart.missing_n or {})),
            ({MissingReason.NO_RECORD: 5}, {MissingReason.NO_RECORD: 1}),
        )
        self.assertIs(chart.weighting, WEIGHTING)
        self.assertEqual((chart.median, chart.quartiles), (None, None))

    def test_a_state_held_by_units_with_the_weight_shows_even_when_its_weight_rounds_to_nothing(self) -> None:
        tallies = {Reading(state='male'): Tally(2, 30.0), Reading(state='other'): Tally(1, 0.2)}
        chart = weighted_distribution(GENDER, Entity.PERSON, tallies, WEIGHTING, None)
        self.assertEqual(
            [(bar.category.key, bar.count, bar.n) for bar in chart.bars], [('male', 30, 2), ('other', 0, 1)]
        )

    def test_a_zero_weight_denominator_has_no_percents(self) -> None:
        tallies = {Reading(state='male'): Tally(2, 0.0), Reading(state='female'): Tally(1, 0.0)}
        chart = weighted_distribution(GENDER, Entity.PERSON, tallies, WEIGHTING, None)
        self.assertEqual([bar.percent for bar in chart.bars], [None, None])
        self.assertEqual(chart.total, 0)

    def test_a_number_distribution_has_a_weighted_median_and_quartiles_over_the_same_buckets(self) -> None:
        values = {10.0: (4, 3.0), 20.0: (1, 1.0), 30.0: (2, 6.0)}
        tallies = {Reading(value=value): Tally(n, weight) for value, (n, weight) in values.items()}
        units = {Reading(value=value): n for value, (n, _) in values.items()}
        weighted = weighted_distribution(HOURS, Entity.PERSON, tallies, WEIGHTING, None)
        plain = distribution(HOURS, Entity.PERSON, units, None)
        self.assertEqual([bar.category for bar in weighted.bars], [bar.category for bar in plain.bars])
        self.assertEqual([bar.n for bar in weighted.bars], [bar.count for bar in plain.bars])
        self.assertEqual(weighted.median, 30.0)  # 3 + 1 of 10 is 4, under half; 30 crosses 5
        self.assertEqual(weighted.quartiles, (quantile({10.0: 3.0, 20.0: 1.0, 30.0: 6.0}, 0.25), 30.0))
        self.assertEqual(plain.median, 10.0)  # the same values, unweighted

    def test_weights_never_change_the_axis(self) -> None:
        generator = random.Random(14)
        for _ in range(20):
            units = {Reading(value=float(generator.randint(0, 90))): generator.randint(1, 20) for _ in range(30)}
            tallies = {reading: Tally(n, n * generator.uniform(0.1, 900.0)) for reading, n in units.items()}
            for concept in (AGE, HOURS):
                weighted = weighted_distribution(concept, Entity.PERSON, tallies, WEIGHTING, None)
                plain = distribution(concept, Entity.PERSON, units, None)
                self.assertEqual([bar.category for bar in weighted.bars], [bar.category for bar in plain.bars])
                self.assertEqual([bar.n for bar in weighted.bars], [bar.count for bar in plain.bars])

    def test_a_crosstab_takes_row_percentages_from_weighted_row_totals(self) -> None:
        tallies = {
            (Reading(state='yes'), Reading(state='male')): Tally(1, 10.0),
            (Reading(state='yes'), Reading(state='female')): Tally(4, 30.0),
            (Reading(state='no'), Reading(state='male')): Tally(5, 20.0),
            (Reading(state='no'), Reading(state='female')): Tally(2, 20.0),
            (Reading(state='no'), Reading(missing=MissingReason.MISSING_CODE)): Tally(3, 9.6),
        }
        chart = weighted_crosstab(MARRIED, GENDER, Entity.PERSON, tallies, WEIGHTING, None)
        self.assertEqual([row.key for row in chart.rows], ['yes', 'no'])
        self.assertEqual([column.key for column in chart.columns], ['male', 'female'])
        self.assertEqual(
            [[(cell.count, cell.n, cell.row_percent) for cell in row] for row in chart.cells],
            [
                [(10, 1, 25.0), (30, 4, 75.0)],
                [(20, 5, 50.0), (20, 2, 50.0)],
            ],
        )
        self.assertEqual((chart.row_totals, chart.row_n), ((40, 40), (5, 7)))
        self.assertEqual((chart.column_totals, chart.column_n), ((30, 50), (6, 6)))
        self.assertEqual((chart.total, chart.n, chart.missing, chart.missing_n), (80, 12, 10, 3))
        self.assertIs(chart.weighting, WEIGHTING)

    def test_a_crosstab_rounds_the_total_from_the_unrounded_sums(self) -> None:
        tallies = {(Reading(state=row), Reading(state='yes')): Tally(1, 0.4) for row in ('male', 'female', 'other')}
        chart = weighted_crosstab(GENDER, MARRIED, Entity.PERSON, tallies, WEIGHTING, None)
        self.assertEqual((sum(chart.row_totals), chart.total), (0, 1))  # 1.2 rounds to 1, though no term does

    def test_unit_tallies_give_the_unweighted_crosstab(self) -> None:
        counts = {
            (Reading(state='yes'), Reading(state='male')): 3,
            (Reading(state='no'), Reading(state='female')): 2,
            (Reading(state='no'), Reading(missing=MissingReason.NO_RECORD)): 1,
        }
        plain = crosstab(MARRIED, GENDER, Entity.PERSON, counts, None)
        weighted = weighted_crosstab(
            MARRIED,
            GENDER,
            Entity.PERSON,
            {pair: Tally(count, float(count)) for pair, count in counts.items()},
            WEIGHTING,
            None,
        )
        self.assertEqual(
            (plain.row_n, plain.column_n, plain.n, plain.missing_n, plain.weighting), (None, None, None, None, None)
        )
        self.assertEqual(
            replace(
                weighted,
                row_n=None,
                column_n=None,
                n=None,
                missing_n=None,
                weighting=None,
                cells=tuple(tuple(replace(cell, n=None) for cell in row) for row in weighted.cells),
            ),
            plain,
        )

    def test_a_comparison_keeps_one_axis_and_each_side_its_own_weighting(self) -> None:
        a = {Reading(state='male'): Tally(2, 20.0)}
        b = {Reading(state='female'): Tally(3, 45.0), Reading(missing=MissingReason.NO_RECORD): Tally(1, 5.0)}
        other = replace(WEIGHTING, covered=4, uncovered=2, population=50)
        chart = weighted_compare_distribution(GENDER, Entity.PERSON, a, b, WEIGHTING, other, None)
        self.assertEqual([bar.category.key for bar in chart.a.bars], ['male', 'female'])
        self.assertEqual([(bar.count, bar.n) for bar in chart.a.bars], [(20, 2), (0, 0)])
        side = chart.b
        self.assertEqual((side.total, side.counts, side.counts_n, side.n), (45, (0, 45), (0, 3), 3))
        self.assertEqual(
            (side.percents, dict(side.missing), dict(side.missing_n or {})),
            ((0.0, 100.0), {MissingReason.NO_RECORD: 5}, {MissingReason.NO_RECORD: 1}),
        )
        self.assertEqual((chart.a.weighting, side.weighting), (WEIGHTING, other))
        plain = compare_distribution(
            GENDER, Entity.PERSON, {Reading(state='male'): 2}, {Reading(state='female'): 3}, None
        )
        self.assertEqual([bar.category for bar in chart.a.bars], [bar.category for bar in plain.a.bars])


class FakeCounts:
    """A port holding one weighted tally per people-set, recording each call."""

    def __init__(
        self, tallies: Mapping[frozenset[int] | None, WeightedTally], counts: WeightedCounts | None = None
    ) -> None:
        self.tallies = tallies
        self.counts_result = counts
        self.calls: list[tuple[str, tuple[Plan, ...], int, frozenset[int] | None, Entity, WeightPlan]] = []
        self.plain: list[tuple[tuple[Plan, ...], int]] = []

    def tally(
        self, plans: tuple[Plan, ...], wave: int, persons: frozenset[int] | None, unit: Entity
    ) -> Mapping[tuple[Reading, ...], int]:
        self.plain.append((plans, wave))
        return {readings: found.n for readings, found in self.tallies[persons].tallies.items()}

    def weighted_tally(
        self, plans: tuple[Plan, ...], wave: int, persons: frozenset[int] | None, unit: Entity, weight: WeightPlan
    ) -> WeightedTally:
        self.calls.append(('tally', plans, wave, persons, unit, weight))
        return self.tallies[persons]

    def weighted_counts(
        self, plan: Plan, persons: frozenset[int] | None, current: int | None, weight: WeightPlan
    ) -> WeightedCounts:
        assert self.counts_result is not None
        self.calls.append(('counts', (plan,), plan.wave, persons, plan.entity, weight))
        return self.counts_result


class FakePlans:
    def __init__(self, *concepts: Concept) -> None:
        self._concepts = {concept.key: concept for concept in concepts}
        self.weights: list[tuple[WeightKind, int]] = []

    def get_concept(self, key: str) -> Concept:
        try:
            return self._concepts[key]
        except KeyError:
            raise ConceptNotFound(key) from None

    def bound_waves(self, key: str) -> tuple[int, ...]:
        return (2,)

    def plan(self, key: str, wave: int) -> Plan:
        concept = self.get_concept(key)
        return Plan(key, wave, concept.entity, concept.kind, (), None, None)

    def weight_plan(self, kind: WeightKind, wave: int) -> WeightPlan:
        self.weights.append((kind, wave))
        return replace(CROSS_SECTIONAL, kind=kind, wave=wave, value=replace(WEIGHT_VALUE, wave=wave))

    def revision(self) -> int:
        return 0


def facade(counts: FakeCounts, *concepts: Concept) -> tuple[DistributionsFacade, FakePlans]:
    plans = FakePlans(*concepts)
    return DistributionsFacade.from_ports(counts=counts, concepts=plans), plans


class WeightedUseCaseTests(unittest.TestCase):
    TALLIES = WeightedTally(
        {
            (Reading(state='male'),): Tally(2, 30.4),
            (Reading(state='female'),): Tally(3, 9.6),
            (Reading(missing=MissingReason.NO_RECORD),): Tally(1, 5.2),
        },
        uncovered=4,
    )

    def test_a_weighted_distribution_asks_the_port_for_the_viewed_wave_and_says_how_it_weighed(self) -> None:
        counts = FakeCounts({None: self.TALLIES})
        chosen, plans = facade(counts, GENDER)
        chart = chosen.distribution('gender', 2, None, None, WeightKind.CROSS_SECTIONAL)
        ((call, plan_list, wave, persons, unit, weight),) = counts.calls
        self.assertEqual(
            (call, plan_list, wave, persons, unit), ('tally', (plans.plan('gender', 2),), 2, None, Entity.PERSON)
        )
        self.assertEqual((weight.kind, weight.wave, weight.value.wave), (WeightKind.CROSS_SECTIONAL, 2, 2))
        self.assertEqual(plans.weights, [(WeightKind.CROSS_SECTIONAL, 2)])
        self.assertEqual(counts.plain, [])
        self.assertEqual(chart.weighting, Weighting(WeightKind.CROSS_SECTIONAL, 'household_weight', 2, 6, 4, 45))
        self.assertEqual(
            [(bar.category.key, bar.count, bar.n) for bar in chart.bars], [('male', 30, 2), ('female', 10, 3)]
        )

    def test_without_a_weight_the_unweighted_port_method_is_used_and_nothing_is_weighted(self) -> None:
        counts = FakeCounts({None: self.TALLIES})
        chosen, plans = facade(counts, GENDER)
        chart = chosen.distribution('gender', 2, None, None)
        self.assertEqual((counts.calls, plans.weights), ([], []))
        self.assertEqual((chart.weighting, chart.n, [bar.n for bar in chart.bars]), (None, None, [None, None]))
        self.assertEqual([bar.count for bar in chart.bars], [2, 3])

    def test_a_panel_weight_is_refused_on_every_single_wave_view_before_the_port_is_asked(self) -> None:
        counts = FakeCounts({None: self.TALLIES, frozenset({1}): self.TALLIES}, WeightedCounts((), None, 0))
        chosen, plans = facade(counts, GENDER, MARRIED)
        panel = WeightKind.PANEL
        refused = (
            lambda: chosen.distribution('gender', 2, None, None, panel),
            lambda: chosen.crosstab('gender', 'married', 2, None, None, panel),
            lambda: chosen.compare_distribution('gender', 2, None, frozenset({1}), None, panel),
            lambda: chosen.compare_crosstab('gender', 'married', 2, None, frozenset({1}), None, panel),
            lambda: chosen.position(plans.plan('gender', 2), current=None, persons=None, weight=panel),
        )
        for call in refused:
            with self.assertRaises(WeightsUnavailable) as raised:
                call()
            self.assertIn('single-wave view', raised.exception.message)
            self.assertEqual(raised.exception.kind, panel)
        self.assertEqual((counts.calls, plans.weights), ([], []))

    def test_the_axis_is_the_same_with_and_without_weights(self) -> None:
        readings = {
            (Reading(value=float(value)),): Tally(n, n * 13.7 + value)
            for value, n in ((3, 4), (17, 2), (40, 9), (90, 1))
        }
        counts = FakeCounts({None: WeightedTally(readings, 0)})
        chosen, _ = facade(counts, AGE, HOURS)
        for key in ('age', 'hours'):
            weighted = chosen.distribution(key, 2, None, None, WeightKind.CROSS_SECTIONAL)
            plain = chosen.distribution(key, 2, None, None)
            self.assertEqual([bar.category for bar in weighted.bars], [bar.category for bar in plain.bars])
            self.assertEqual([bar.n for bar in weighted.bars], [bar.count for bar in plain.bars])

    def test_a_weighted_crosstab_and_comparison_weigh_each_side_with_the_same_plan(self) -> None:
        side_a = WeightedTally({(Reading(state='yes'), Reading(state='male')): Tally(2, 20.0)}, 3)
        side_b = WeightedTally({(Reading(state='no'), Reading(state='female')): Tally(3, 45.0)}, 1)
        counts = FakeCounts({None: side_a, frozenset({1}): side_b})
        chosen, _ = facade(counts, MARRIED, GENDER)
        chart = chosen.compare_crosstab('married', 'gender', 2, None, frozenset({1}), None, WeightKind.CROSS_SECTIONAL)
        self.assertEqual([call[3] for call in counts.calls], [None, frozenset({1})])
        self.assertIs(counts.calls[0][5], counts.calls[1][5])
        self.assertEqual((chart.a.weighting.uncovered, chart.b.weighting.uncovered), (3, 1))  # type: ignore[union-attr]
        self.assertEqual((chart.a.total, chart.b.total, chart.b.n), (20, 45, 3))
        wide = chosen.crosstab('married', 'gender', 2, None, None, WeightKind.CROSS_SECTIONAL)
        self.assertEqual((wide.total, wide.n, wide.weighting.covered), (20, 2, 2))  # type: ignore[union-attr]

    def test_a_weighted_number_card_is_the_hand_computed_weighted_position(self) -> None:
        group = WeightedGroup(
            DERIVED_GROUP, {1.0: Tally(2, 2.4), 2.0: Tally(4, 5.0), 3.0: Tally(3, 2.6)}, Tally(2, 3.0)
        )
        counts = FakeCounts({}, WeightedCounts((group,), None, 7))
        chosen, _ = facade(counts)
        found = chosen.position(
            Plan('hours', 2, Entity.PERSON, Kind.NUMBER, (), None, None),
            current=None,
            persons=None,
            weight=WeightKind.CROSS_SECTIONAL,
        )
        assert found.numeric is not None
        self.assertEqual((found.total, found.excluded, found.n), (13, 3, 11))
        self.assertEqual(
            (found.numeric.count, found.numeric.below, found.numeric.equal, found.numeric.above), (10, 0, 0, 0)
        )
        self.assertEqual(found.numeric.median, 2.0)
        self.assertEqual(found.weighting, Weighting(WeightKind.CROSS_SECTIONAL, 'household_weight', 2, 11, 7, 13))

    def test_a_weighted_category_card_uses_weight_shares_and_same_as_you(self) -> None:
        group = WeightedGroup(DERIVED_GROUP, {1.0: Tally(5, 60.0), 2.0: Tally(4, 40.0)}, Tally(0, 0.0))
        counts = FakeCounts({}, WeightedCounts((group,), None, 0))
        chosen, _ = facade(counts)
        found = chosen.position(
            Plan('health', 2, Entity.PERSON, Kind.CATEGORY, (), None, None),
            current=None,
            persons=None,
            weight=WeightKind.CROSS_SECTIONAL,
        )
        self.assertEqual(
            [(share.value, share.count, share.percent, share.n) for share in found.categories],
            [(1.0, 60, 60.0, 5), (2.0, 40, 40.0, 4)],
        )
        self.assertIsNone(found.same_percent)
