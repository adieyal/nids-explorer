"""The weighted tallies and counts on the real database (docs/design/phase7.md §2.1, §2.4, §2.7).

The weighted sums and carriers are the survey's: the post-stratified household weight sums to the South African
population when read for resident members, and the panel weight is carried by continuing members interviewed in the
wave.
"""

from collections import defaultdict
import json
from pathlib import Path
import unittest

from explorer.composition import build_concepts, build_distributions, connect
from explorer.modules.concepts import Entity, Tally, WeightKind, WeightPlan
from explorer.modules.distributions import Reading
from explorer.persistence.duckdb.distributions.counts import DuckDbValueCounts
from tests.user_concepts import temp_store_path

FIXTURES = Path(__file__).parent / 'fixtures' / 'phase7'
CARRIERS = {1: 7296, 2: 6782, 3: 8033, 4: 9620}  # households with `wgt`
RESIDENTS = {1: 28226, 2: 29373, 3: 33078, 4: 37979}  # their resident members
HOUSEHOLDS_MILLIONS = {1: 14.0, 2: 13.9, 3: 15.7, 4: 17.1}
PEOPLE_MILLIONS = {1: 49.3, 2: 50.8, 3: 53.2, 4: 55.0}
PANEL = {2: (22059, 45.2), 3: (23198, 47.1), 4: (23538, 48.5)}


class WeightedCountsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection, temp_store_path())
        cls.counter = DuckDbValueCounts(cls.connection)
        cls.distributions = build_distributions(cls.connection, cls.concepts)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def cross_sectional(self, wave: int) -> WeightPlan:
        return self.concepts.weight_plan(WeightKind.CROSS_SECTIONAL, wave)

    def covered(self, tallies: dict[tuple[Reading, ...], Tally]) -> tuple[int, float]:
        return sum(t.n for t in tallies.values()), sum(t.weight for t in tallies.values())

    def test_people_carry_the_household_weight_when_resident_and_sum_to_the_population(self) -> None:
        for wave, residents in RESIDENTS.items():
            with self.subTest(wave=wave):
                found = self.counter.weighted_tally(
                    (self.concepts.plan('gender', wave),), wave, None, Entity.PERSON, self.cross_sectional(wave)
                )
                n, weight = self.covered(dict(found.tallies))
                self.assertEqual(n, residents)
                self.assertAlmostEqual(weight / 1e6, PEOPLE_MILLIONS[wave], delta=0.05)
                records = self.connection.execute('SELECT count(*) FROM person_wave WHERE wave = ?', [wave]).fetchone()
                assert records is not None
                self.assertEqual(n + found.uncovered, records[0])

    def test_non_residents_of_a_weighted_household_do_not_carry_its_weight(self) -> None:
        row = self.connection.execute(
            """SELECT count(*) FROM person_wave p JOIN household_derived h ON h.hhid = p.hhid AND h.wave = p.wave
               WHERE p.wave = 2 AND h.wgt > 0 AND NOT coalesce(p.is_resident, FALSE)"""
        ).fetchone()
        assert row is not None
        self.assertEqual(row[0], 718)
        found = self.counter.weighted_tally(
            (self.concepts.plan('gender', 2),), 2, None, Entity.PERSON, self.cross_sectional(2)
        )
        self.assertEqual((sum(t.n for t in found.tallies.values()), found.uncovered), (29373, 35216 - 29373))
        unweighted = self.connection.execute(
            """SELECT count(*) FROM person_wave p LEFT JOIN household_derived h ON h.hhid = p.hhid AND h.wave = p.wave
               WHERE p.wave = 2 AND coalesce(h.wgt, 0) <= 0"""
        ).fetchone()
        assert unweighted is not None
        self.assertEqual(found.uncovered, 718 + unweighted[0])  # non-residents, and people of households without one

    def test_households_carry_their_weight_directly(self) -> None:
        for wave, carriers in CARRIERS.items():
            with self.subTest(wave=wave):
                found = self.counter.weighted_tally(
                    (self.concepts.plan('household_residents', wave),),
                    wave,
                    None,
                    Entity.HOUSEHOLD,
                    self.cross_sectional(wave),
                )
                n, weight = self.covered(dict(found.tallies))
                self.assertEqual(n, carriers)
                self.assertAlmostEqual(weight / 1e6, HOUSEHOLDS_MILLIONS[wave], delta=0.05)
        wave_one = self.counter.weighted_tally(
            (self.concepts.plan('household_residents', 1),), 1, None, Entity.HOUSEHOLD, self.cross_sectional(1)
        )
        self.assertAlmostEqual(self.covered(dict(wave_one.tallies))[1] / 1e6, 13.96, delta=0.005)
        self.assertEqual(wave_one.uncovered, 0)

    def test_panel_weights_are_carried_by_continuing_members_interviewed_in_the_wave(self) -> None:
        for wave, (carriers, millions) in PANEL.items():
            with self.subTest(wave=wave):
                weight = self.concepts.weight_plan(WeightKind.PANEL, wave)
                found = self.counter.weighted_tally(
                    (self.concepts.plan('gender', wave),), wave, None, Entity.PERSON, weight
                )
                n, total = self.covered(dict(found.tallies))
                self.assertEqual(n, carriers)
                self.assertAlmostEqual(total / 1e6, millions, delta=0.05)

    def test_a_panel_weight_cannot_weigh_households(self) -> None:
        with self.assertRaises(ValueError):
            self.counter.weighted_tally(
                (self.concepts.plan('household_residents', 2),),
                2,
                None,
                Entity.HOUSEHOLD,
                self.concepts.weight_plan(WeightKind.PANEL, 2),
            )

    def test_a_restricted_tally_equals_a_reference_computed_from_the_values_and_the_weights(self) -> None:
        rows = self.connection.execute('SELECT pid FROM person_wave WHERE wave = 2 ORDER BY pid LIMIT 3000').fetchall()
        members = frozenset(pid for (pid,) in rows)
        weights = dict(
            self.connection.execute(
                """SELECT p.pid, h.wgt FROM person_wave p JOIN household_derived h ON h.hhid = p.hhid AND h.wave = 2
                   WHERE p.wave = 2 AND p.is_resident AND h.wgt > 0"""
            ).fetchall()
        )
        expected: dict[Reading, list[float]] = defaultdict(lambda: [0, 0.0])
        for value in self.concepts.values('gender', 2, members):
            if value.id in weights:
                reading = (
                    Reading(state=value.state)
                    if value.missing_reason is None
                    else Reading(missing=value.missing_reason)
                )
                expected[reading][0] += 1
                expected[reading][1] += weights[value.id]
        covered = len(members & weights.keys())
        found = self.counter.weighted_tally(
            (self.concepts.plan('gender', 2),), 2, members, Entity.PERSON, self.cross_sectional(2)
        )
        tallies = {readings[0]: (t.n, t.weight) for readings, t in found.tallies.items()}
        for reading, (n, weight) in expected.items():
            self.assertEqual(tallies[reading][0], n, reading)
            self.assertAlmostEqual(tallies[reading][1], weight, places=3, msg=str(reading))
        self.assertEqual(sum(n for n, _ in tallies.values()), covered)
        self.assertEqual(found.uncovered, len(members) - covered)

    def test_weighted_counts_cover_the_relation_rows_that_carry_the_weight(self) -> None:
        plan = self.concepts.plan('marital_status', 2)
        found = self.counter.weighted_counts(plan, None, None, self.cross_sectional(2))
        usable = sum(t.n for group in found.groups for t in (*group.values.values(), group.unusable))
        reference = self.connection.execute(
            """SELECT count(*) FROM person_wave p JOIN household_derived h ON h.hhid = p.hhid AND h.wave = 2
               WHERE p.wave = 2 AND p.is_resident AND h.wgt > 0
                 AND p.pid IN (SELECT pid FROM adult WHERE wave = 2 UNION SELECT pid FROM proxy WHERE wave = 2)"""
        ).fetchone()
        assert reference is not None
        self.assertEqual(usable, reference[0])
        everyone = self.counter.counts(plan, None, None)
        relation_rows = sum(sum(g.values.values()) + g.unusable for g in everyone.groups)
        self.assertEqual(usable + found.uncovered, relation_rows)

    def test_a_weighted_card_for_a_household_concept_reads_the_household_weight(self) -> None:
        plan = self.concepts.plan('household_residents', 1)
        found = self.counter.weighted_counts(plan, None, 101012, self.cross_sectional(1))
        self.assertEqual(found.uncovered, 0)
        (group,) = found.groups
        n = sum(t.n for t in group.values.values()) + group.unusable.n
        self.assertEqual(n, CARRIERS[1])
        self.assertAlmostEqual(
            (sum(t.weight for t in group.values.values()) + group.unusable.weight) / 1e6, 13.96, delta=0.005
        )
        assert found.current is not None
        self.assertEqual(found.current.id, 101012)

    def test_the_cache_is_keyed_on_the_weight_plan(self) -> None:
        counter = DuckDbValueCounts(self.connection)
        plans = (self.concepts.plan('gender', 3),)
        cs = self.concepts.weight_plan(WeightKind.CROSS_SECTIONAL, 3)
        panel = self.concepts.weight_plan(WeightKind.PANEL, 3)
        first = counter.weighted_tally(plans, 3, None, Entity.PERSON, cs)
        self.assertIs(counter.weighted_tally(plans, 3, None, Entity.PERSON, cs), first)
        other = counter.weighted_tally(plans, 3, None, Entity.PERSON, panel)
        self.assertIsNot(other, first)
        self.assertNotEqual(self.covered(dict(other.tallies))[0], self.covered(dict(first.tallies))[0])
        self.assertEqual(counter._weighted.cache_info().hits, 1)


class FixtureUseCaseTests(unittest.TestCase):
    """The use cases give `distribution_weighted.json` and `crosstab_weighted.json` their shape, from the real data.

    The fixtures' own numbers are illustrations (their coverage, 30,285 of 35,216 people and 48.5 million, is not what
    the database holds: 29,373 and 50.8 million), so the values are checked against the same identities the fixtures
    satisfy and against the database, not against the fixture's digits.
    """

    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection, temp_store_path())
        cls.distributions = build_distributions(cls.connection, cls.concepts)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def test_a_weighted_category_distribution_has_the_fixtures_bars_and_identities(self) -> None:
        fixture = json.loads((FIXTURES / 'distribution_weighted.json').read_text(encoding='utf-8'))
        chart = self.distributions.distribution('marital_status', 2, None, None, WeightKind.CROSS_SECTIONAL)
        self.assertEqual(
            [(bar.category.key, bar.category.label) for bar in chart.bars],
            [(bar['key'], bar['label']) for bar in fixture['bars']],
        )
        self.assertEqual(chart.concept.key, fixture['concept'])
        self.assertEqual(sorted(reason.value for reason in chart.missing), sorted(fixture['missing']))
        self.assertEqual(sorted(reason.value for reason in (chart.missing_n or {})), sorted(fixture['missing_n']))
        weighting = chart.weighting
        assert weighting is not None
        self.assertEqual((weighting.kind.value, weighting.concept, weighting.wave), ('cs', 'household_weight', 2))
        self.assertEqual((weighting.covered, weighting.uncovered, weighting.population), (29373, 5843, 50771827))
        self.assertEqual(chart.n, sum(bar.n or 0 for bar in chart.bars))
        self.assertEqual(weighting.covered, (chart.n or 0) + sum((chart.missing_n or {}).values()))
        self.assertLessEqual(abs(chart.total + sum(chart.missing.values()) - weighting.population), 3)
        for bar in chart.bars:
            self.assertAlmostEqual(bar.percent or 0.0, 100 * bar.count / chart.total, delta=0.001)

    def test_a_weighted_crosstab_has_the_fixtures_rows_columns_and_identities(self) -> None:
        fixture = json.loads((FIXTURES / 'crosstab_weighted.json').read_text(encoding='utf-8'))
        chart = self.distributions.crosstab('marital_status', 'gender', 2, None, None, WeightKind.CROSS_SECTIONAL)
        self.assertEqual([row.key for row in chart.rows], [row['key'] for row in fixture['rows']])
        self.assertEqual([column.key for column in chart.columns], [column['key'] for column in fixture['columns']])
        assert chart.row_n is not None and chart.column_n is not None
        self.assertEqual(chart.n, sum(chart.row_n))
        self.assertEqual(chart.n, sum(chart.column_n))
        for row, total, n in zip(chart.cells, chart.row_totals, chart.row_n, strict=True):
            self.assertEqual(sum(cell.n or 0 for cell in row), n)
            self.assertLessEqual(abs(sum(cell.count for cell in row) - total), len(row))
        assert chart.weighting is not None
        self.assertEqual((chart.weighting.covered, chart.weighting.uncovered), (29373, 5843))
        self.assertEqual(chart.weighting.covered, (chart.n or 0) + (chart.missing_n or 0))
