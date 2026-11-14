"""Distribution statistics, the sample-position and coverage use cases with fake ports, and the DuckDB adapter."""

from collections.abc import Mapping
from statistics import median, quantiles
import unittest

from explorer.composition import build_concepts, connect
from explorer.modules.concepts import (
    Binding,
    Concept,
    ConceptNotFound,
    ConceptValue,
    Entity,
    FrozenMap,
    Kind,
    MissingReason,
    Source,
    State,
    SurveyModule,
)
from explorer.modules.concepts import ValuePlan as Plan
from explorer.modules.distributions import (
    CategoryShare,
    Counts,
    DistributionsFacade,
    GroupCounts,
    NumericPosition,
    Outcome,
    SamplePosition,
    WaveCoverage,
)
from explorer.modules.distributions.domain.statistics import quantile
from explorer.persistence.duckdb.distributions.counts import DuckDbValueCounts
from tests.user_concepts import temp_store_path

ADULT = Source(SurveyModule.ADULT, 'a_hldes', 'adult', frozenset({-9}), FrozenMap({1: 'good', 2: 'poor'}), FrozenMap())
CHILD = Source(SurveyModule.CHILD, 'c_hldes', 'child', frozenset({-9}), FrozenMap({1: 'good', 2: 'poor'}), FrozenMap())


HEALTH = Concept(
    'health',
    'Health',
    Entity.PERSON,
    Kind.CATEGORY,
    '',
    '',
    (State('good', 'Good'), State('poor', 'Poor')),
    (Binding((3, 1), (ADULT, CHILD), None, None),),
)
HOURS = Concept('hours', 'Hours', Entity.PERSON, Kind.NUMBER, '', '', (), (Binding((2,), (ADULT,), 0, 168),))


class FakeCounts:
    def __init__(self, counts: Counts, outcomes: Mapping[int, Mapping[Outcome, int]] | None = None) -> None:
        self.result = counts
        self.by_wave = outcomes or {}
        self.calls: list[tuple[Plan, frozenset[int] | None, int | None]] = []

    def counts(self, plan: Plan, persons: frozenset[int] | None, current: int | None) -> Counts:
        self.calls.append((plan, persons, current))
        return self.result

    def outcomes(self, plan: Plan) -> Mapping[Outcome, int]:
        return self.by_wave[plan.wave]


class FakePlans:
    def __init__(self, *concepts: Concept) -> None:
        self._concepts = {concept.key: concept for concept in concepts}

    def get_concept(self, key: str) -> Concept:
        try:
            return self._concepts[key]
        except KeyError:
            raise ConceptNotFound(key) from None

    def bound_waves(self, key: str) -> tuple[int, ...]:
        return tuple(sorted(wave for binding in self.get_concept(key).bindings for wave in binding.waves))

    def plan(self, key: str, wave: int) -> Plan:
        concept = self.get_concept(key)
        binding = next(binding for binding in concept.bindings if wave in binding.waves)
        return Plan(key, wave, concept.entity, concept.kind, binding.sources, binding.minimum, binding.maximum)


def plan(kind: Kind) -> Plan:
    return Plan('health', 1, Entity.PERSON, kind, (ADULT, CHILD), None, None)


def position(kind: Kind, counts: Counts, current: int | None = 7) -> SamplePosition:
    facade = DistributionsFacade.from_ports(counts=FakeCounts(counts), concepts=FakePlans())
    return facade.position(plan(kind), current=current, persons=None)


class NumericPositionTests(unittest.TestCase):
    def numeric(self, values: list[float], current: float | None) -> NumericPosition:
        counts: dict[float, int] = {}
        for value in values:
            counts[value] = counts.get(value, 0) + 1
        result = position(
            Kind.NUMBER,
            Counts(
                (GroupCounts('adult', counts, 0),),
                ConceptValue(7, 1, current, None, None if current is not None else MissingReason.MISSING_CODE, ADULT),
            ),
        )
        assert result.numeric is not None
        return result.numeric

    def test_midpoint_ties_empty_and_single_value(self) -> None:
        result = self.numeric([30, 20, 10, 20], 20)
        self.assertEqual((result.below, result.equal, result.above, result.count), (1, 2, 1, 4))
        self.assertEqual((result.percentile, result.median), (50, 20))
        self.assertEqual(self.numeric([], 20), NumericPosition(0, None, 0, 0, 0, None))
        self.assertEqual(self.numeric([7], 7).percentile, 50)
        self.assertEqual(self.numeric([1, 2, 3], None), NumericPosition(3, None, 0, 0, 0, 2))

    def test_median_matches_the_statistics_module(self) -> None:
        for values in ([1.0], [1.0, 2.0], [5.0, 1.0, 1.0, 9.0], [2.5, 2.5, 7.0], [-3.0, 4.0, 4.0, 4.0, 10.0, 11.0]):
            with self.subTest(values):
                self.assertEqual(self.numeric(values, None).median, median(values))

    def test_quantiles_match_the_statistics_module(self) -> None:
        for values in ([1.0], [1.0, 2.0], [5.0, 1.0, 1.0, 9.0], [2.5, 2.5, 7.0], [-3.0, 4.0, 4.0, 4.0, 10.0, 11.0]):
            counts: dict[float, int] = {}
            for value in values:
                counts[value] = counts.get(value, 0) + 1
            with self.subTest(values):
                self.assertEqual(quantile(counts, 0.5), median(values))
                if len(values) > 1:
                    expected = quantiles(values, n=4, method='inclusive')
                    self.assertAlmostEqual(quantile(counts, 0.25), expected[0])
                    self.assertAlmostEqual(quantile(counts, 0.75), expected[2])

    def test_current_value_outside_the_group_still_has_a_position(self) -> None:
        result = self.numeric([10, 20], 15)
        self.assertEqual((result.below, result.equal, result.above, result.percentile), (1, 0, 1, 50))


class CategoryShareTests(unittest.TestCase):
    def shares(self, counts: dict[float, int], current: float | None) -> SamplePosition:
        record = ConceptValue(7, 1, current, None, None, ADULT) if current is not None else None
        return position(Kind.CATEGORY, Counts((GroupCounts('adult', counts, 3),), record))

    def test_top_four_then_current_then_the_rest(self) -> None:
        result = self.shares({1: 50, 2: 40, 3: 30, 4: 20, 5: 10, 6: 5}, 6)
        self.assertEqual(
            [(share.value, share.count, share.current) for share in result.categories],
            [(1, 50, False), (2, 40, False), (3, 30, False), (4, 20, False), (6, 5, True), (None, 10, False)],
        )
        self.assertAlmostEqual(sum(share.percent for share in result.categories), 100)
        self.assertAlmostEqual(result.same_percent, 100 * 5 / 155)
        self.assertEqual((result.total, result.excluded, result.numeric), (158, 3, None))

    def test_equal_counts_keep_source_order(self) -> None:
        result = self.shares({3: 67, 1: 67, 2: 69}, None)
        self.assertEqual([share.value for share in result.categories], [2, 3, 1])
        self.assertIsNone(result.same_percent)

    def test_current_missing_from_the_group_and_empty_groups(self) -> None:
        result = self.shares({1: 2}, 2)
        self.assertEqual(result.categories, (CategoryShare(1, 2, 100.0, False),))
        self.assertEqual(result.same_percent, 0.0)
        empty = self.shares({}, 1)
        self.assertEqual((empty.categories, empty.same_percent), ((), None))


class SamplePositionTests(unittest.TestCase):
    def test_compares_within_the_group_of_the_source_holding_the_record(self) -> None:
        groups = (GroupCounts('adult', {1: 10}, 1), GroupCounts('child', {2: 4}, 2))
        child = ConceptValue(7, 1, 2.0, 'poor', None, CHILD)
        result = position(Kind.CATEGORY, Counts(groups, child))
        self.assertEqual((result.source, result.total, result.excluded), (CHILD, 6, 2))
        self.assertEqual(result.same_percent, 100)

    def test_without_a_record_the_first_source_group_is_shown(self) -> None:
        groups = (GroupCounts('child', {2: 4}, 2),)
        result = position(Kind.CATEGORY, Counts(groups, None), current=None)
        self.assertEqual((result.source, result.total, result.current), (ADULT, 0, None))

    def test_unusable_current_value_is_not_ranked(self) -> None:
        missing = ConceptValue(7, 1, -9.0, None, MissingReason.MISSING_CODE, ADULT)
        result = position(Kind.NUMBER, Counts((GroupCounts('adult', {1: 1}, 1),), missing))
        self.assertEqual(result.numeric, NumericPosition(1, None, 0, 0, 0, 1))

    def test_passes_plan_persons_and_current_to_the_port(self) -> None:
        port = FakeCounts(Counts((), None))
        facade = DistributionsFacade.from_ports(counts=port, concepts=FakePlans())
        facade.position(plan(Kind.NUMBER), current=5, persons=frozenset({5}))
        self.assertEqual(port.calls, [(plan(Kind.NUMBER), frozenset({5}), 5)])


class CoverageTests(unittest.TestCase):
    def coverage(self, key: str, outcomes: Mapping[int, Mapping[Outcome, int]]) -> tuple[WaveCoverage, ...]:
        facade = DistributionsFacade.from_ports(
            counts=FakeCounts(Counts((), None), outcomes), concepts=FakePlans(HEALTH, HOURS)
        )
        return facade.coverage(key)

    def test_category_counts_every_state_and_missing_reasons_in_order_per_bound_wave(self) -> None:
        result = self.coverage(
            'health',
            {
                1: {(None, MissingReason.UNMAPPED): 1, ('good', None): 5, (None, MissingReason.MISSING_CODE): 3},
                3: {(None, MissingReason.MISSING_CODE): 2},
            },
        )
        self.assertEqual(
            result,
            (
                WaveCoverage(1, 5, {'good': 5, 'poor': 0}, {MissingReason.MISSING_CODE: 3, MissingReason.UNMAPPED: 1}),
                WaveCoverage(3, 0, {'good': 0, 'poor': 0}, {MissingReason.MISSING_CODE: 2}),
            ),
        )
        self.assertEqual(list(result[0].missing), [MissingReason.MISSING_CODE, MissingReason.UNMAPPED])

    def test_numbers_have_no_states(self) -> None:
        result = self.coverage('hours', {2: {(None, None): 9, (None, MissingReason.OUT_OF_RANGE): 1}})
        self.assertEqual(result, (WaveCoverage(2, 9, None, {MissingReason.OUT_OF_RANGE: 1}),))

    def test_unknown_concept(self) -> None:
        with self.assertRaises(ConceptNotFound):
            self.coverage('nothing', {})


class DuckDbValueCountsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection, temp_store_path())
        cls.counter = DuckDbValueCounts(cls.connection)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def test_counts_usable_values_per_group_in_first_appearance_order(self) -> None:
        result = self.counter.counts(self.concepts.plan('perceived_health', 4), None, 760135)
        groups = {group.group: group for group in result.groups}
        expected = self.connection.execute(
            """SELECT c_hldes, count(*), min(rowid) AS first FROM child
               WHERE wave = 4 AND c_hldes IN (1, 2, 3, 4, 5) GROUP BY c_hldes ORDER BY first"""
        ).fetchall()
        self.assertEqual(list(groups['child'].values.items()), [(float(code), count) for code, count, _ in expected])
        children = self.connection.execute('SELECT count(*) FROM child WHERE wave = 4').fetchone()[0]
        self.assertEqual(sum(groups['child'].values.values()) + groups['child'].unusable, children)
        self.assertEqual(set(groups), {'adult', 'child'})
        assert result.current is not None
        self.assertEqual((result.current.id, result.current.group), (760135, 'child'))

    def test_outcomes_count_relation_rows_by_state_and_missing_reason(self) -> None:
        result = self.counter.outcomes(self.concepts.plan('marital_status', 2))
        married = self.connection.execute(
            """SELECT (SELECT count(*) FROM adult WHERE wave = 2 AND a_marstt = 1)
                    + (SELECT count(*) FROM proxy WHERE wave = 2 AND p_marstt = 1)"""
        ).fetchone()[0]
        self.assertEqual(result[('married', None)], married)
        records = self.connection.execute(
            'SELECT (SELECT count(*) FROM adult WHERE wave = 2) + (SELECT count(*) FROM proxy WHERE wave = 2)'
        ).fetchone()[0]
        self.assertEqual(sum(result.values()), records)
        self.assertEqual({reason for _, reason in result}, {None, MissingReason.MISSING_CODE})

    def test_current_ignores_persons_and_absent_records_are_none(self) -> None:
        plan = self.concepts.plan('household_income', 4)
        result = self.counter.counts(plan, frozenset({314585}), 407986)
        self.assertEqual(
            [(group.group, sum(group.values.values())) for group in result.groups], [('household_derived', 1)]
        )
        assert result.current is not None
        self.assertEqual(result.current.value, 1670.0)
        outside = self.connection.execute('SELECT min(hhid) FROM household_derived WHERE wave = 4').fetchone()[0]
        other = self.counter.counts(plan, frozenset({314585}), outside)
        self.assertEqual(other.current and other.current.id, outside)
        self.assertIsNone(self.counter.counts(plan, None, 1).current)
        self.assertIsNone(self.counter.counts(plan, None, None).current)


if __name__ == '__main__':
    unittest.main()
