"""Charts of a concept over a selection: buckets and labels, counting, the DuckDB tally and the `/distribution` API."""

from dataclasses import replace
from pathlib import Path
import tempfile
from typing import ClassVar
import unittest

from explorer.app import create_app
from explorer.composition import build_concepts, connect
from explorer.modules.concepts import Binding, Concept, Entity, Kind, MissingReason, State
from explorer.modules.distributions import Reading
from explorer.modules.distributions.domain.charts import (
    axis,
    bucket_label,
    chart_unit,
    crosstab,
    default_edges,
    distribution,
)
from explorer.modules.rules import And, InRange, InStates, ViewWave
from explorer.persistence.duckdb.distributions.counts import DuckDbValueCounts

JSON = {'Accept': 'application/json'}
BINDING = Binding(waves=(1,), sources=(), minimum=None, maximum=None)
AGE = Concept('age', 'Age', Entity.PERSON, Kind.NUMBER, 'years', '', (), (BINDING,), buckets=(0.0, 15.0, 65.0))
SIZE = Concept('size', 'Size', Entity.HOUSEHOLD, Kind.NUMBER, '', '', (), (BINDING,), buckets=(1.0, 2.0, 3.0, 5.0))
HOURS = Concept('hours', 'Hours', Entity.PERSON, Kind.NUMBER, '', '', (), (BINDING,))
PAY = Concept('pay', 'Pay', Entity.PERSON, Kind.MONEY, '', '', (), (BINDING,), buckets=(0.0, 2000.0))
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


def number(value: float) -> Reading:
    return Reading(value=value)


def state(key: str) -> Reading:
    return Reading(state=key)


def missing(reason: MissingReason) -> Reading:
    return Reading(missing=reason)


class BucketTests(unittest.TestCase):
    def test_curated_edges_make_whole_number_labels_and_an_open_last_bucket(self) -> None:
        chart = distribution(AGE, Entity.PERSON, {number(0): 2, number(14): 1, number(15): 3, number(130): 4}, None)
        self.assertEqual(
            [(bar.category.label, bar.count) for bar in chart.bars], [('0–14', 3), ('15–64', 3), ('65+', 4)]
        )
        self.assertEqual(
            [bar.category.condition for bar in chart.bars],
            [
                InRange('age', 0.0, 15.0, False, ViewWave()),
                InRange('age', 15.0, 65.0, False, ViewWave()),
                InRange('age', 65.0, None, False, ViewWave()),
            ],
        )
        self.assertEqual([bar.category.key for bar in chart.bars], ['0..<15', '15..<65', '65..'])

    def test_single_value_buckets_read_as_that_value(self) -> None:
        chart = distribution(SIZE, Entity.HOUSEHOLD, {number(1): 1, number(4): 2, number(9): 1}, None)
        self.assertEqual([bar.category.label for bar in chart.bars], ['1', '2', '3–4', '5+'])

    def test_values_under_the_first_edge_get_an_open_bucket_only_when_present(self) -> None:
        chart = distribution(SIZE, Entity.HOUSEHOLD, {number(0): 2, number(1): 1}, None)
        self.assertEqual([(bar.category.label, bar.count) for bar in chart.bars][:2], [('<1', 2), ('1', 1)])
        self.assertEqual(chart.bars[0].category.condition, InRange('size', None, 1.0, False, ViewWave()))

    def test_fractional_values_make_exclusive_labels(self) -> None:
        chart = distribution(AGE, Entity.PERSON, {number(14.5): 1}, None)
        self.assertEqual([bar.category.label for bar in chart.bars], ['0–<15', '15–<65', '65+'])

    def test_money_labels_match_the_legacy_income_chart(self) -> None:
        self.assertEqual(bucket_label(Kind.MONEY, 0.0, 2000.0, True), 'R0–<2,000')
        self.assertEqual(bucket_label(Kind.MONEY, 20000.0, None, True), 'R20,000+')
        self.assertEqual(bucket_label(Kind.MONEY, None, 0.0, True), '<R0')
        self.assertEqual(bucket_label(Kind.NUMBER, 1000.0, 2000.0, True), '1,000–1,999')
        self.assertEqual(bucket_label(Kind.NUMBER, 0.5, 1.5, False), '0.5–<1.5')

    def test_default_buckets_span_the_central_values_with_round_edges(self) -> None:
        counts = {float(value): 1 for value in range(101)}
        self.assertEqual(default_edges(counts, True), (0.0, 20.0, 40.0, 60.0, 80.0))
        outliers = {**{number(float(value)): 1 for value in range(101)}, number(-50): 1, number(10_000): 1}
        chart = distribution(HOURS, Entity.PERSON, outliers, None)
        self.assertEqual(
            [(bar.category.label, bar.count) for bar in chart.bars],
            [('<0', 1), ('0–19', 20), ('20–39', 20), ('40–59', 20), ('60–79', 20), ('80+', 22)],
        )
        self.assertEqual(sum(bar.count for bar in chart.bars), 103)

    def test_whole_values_start_at_the_smallest_observed_value(self) -> None:
        scale = {float(value): 10 for value in range(1, 11)}
        self.assertEqual(default_edges(scale, True), (1.0, 3.0, 5.0, 7.0, 9.0))
        chart = distribution(HOURS, Entity.PERSON, {number(float(value)): 1 for value in range(1, 11)}, None)
        self.assertEqual([bar.category.label for bar in chart.bars], ['1–2', '3–4', '5–6', '7–8', '9+'])

    def test_default_buckets_of_small_fractional_ranges(self) -> None:
        counts = {round(0.1 * step, 1): 1 for step in range(11)}
        edges = default_edges(counts, False)
        self.assertEqual(edges, (0.0, 0.2, 0.4, 0.6, 0.8))
        self.assertEqual(axis(HOURS, counts).categories[1].label, '0.2–<0.4')

    def test_whole_values_never_get_buckets_narrower_than_one(self) -> None:
        self.assertEqual(default_edges({1.0: 5, 2.0: 5, 3.0: 5}, True), (1.0, 2.0))

    def test_one_repeated_value_is_one_bucket_and_no_values_are_none(self) -> None:
        self.assertEqual(default_edges({7.0: 3}, True), (7.0,))
        self.assertEqual(default_edges({}, True), ())
        empty = distribution(HOURS, Entity.PERSON, {missing(MissingReason.NO_RECORD): 4}, None)
        self.assertEqual((empty.bars, empty.total, empty.median), ((), 0, None))


class CountingTests(unittest.TestCase):
    def test_percentages_exclude_missing_values_which_are_counted_by_reason(self) -> None:
        counts = {
            state('female'): 3,
            state('male'): 1,
            missing(MissingReason.UNMAPPED): 1,
            missing(MissingReason.NO_RECORD): 5,
        }
        chart = distribution(GENDER, Entity.PERSON, counts, None)
        self.assertEqual(
            [(bar.category.label, bar.count, bar.percent) for bar in chart.bars],
            [('Male', 1, 25.0), ('Female', 3, 75.0)],
        )
        self.assertEqual(chart.total, 4)
        self.assertEqual(list(chart.missing.items()), [(MissingReason.NO_RECORD, 5), (MissingReason.UNMAPPED, 1)])
        self.assertIsNone(chart.median)

    def test_number_charts_have_the_median_of_the_raw_values(self) -> None:
        chart = distribution(AGE, Entity.PERSON, {number(10): 1, number(20): 1, number(70): 2}, None)
        self.assertEqual(chart.median, 45.0)

    def test_empty_selection_has_no_percentages(self) -> None:
        chart = distribution(AGE, Entity.PERSON, {}, None)
        self.assertEqual([bar.percent for bar in chart.bars], [None, None, None])

    def test_drill_down_adds_the_bar_condition_once(self) -> None:
        male = InStates('gender', ('male',), ViewWave())
        current = And((InRange('age', 20.0, 30.0, True, ViewWave()), male))
        chart = distribution(GENDER, Entity.PERSON, {state('male'): 2, state('female'): 1}, current)
        self.assertEqual(chart.bars[0].drill, current)
        self.assertEqual(chart.bars[1].drill.children, (*current.children, InStates('gender', ('female',), ViewWave())))
        self.assertEqual(distribution(GENDER, Entity.PERSON, {state('male'): 1}, None).bars[0].drill, And((male,)))

    def test_crosstab_has_row_percentages_totals_and_both_conditions(self) -> None:
        counts = {
            (number(10), state('male')): 1,
            (number(10), state('female')): 3,
            (number(70), state('female')): 2,
            (number(70), missing(MissingReason.MISSING_CODE)): 4,
            (missing(MissingReason.NO_RECORD), state('male')): 5,
        }
        table = crosstab(AGE, GENDER, Entity.PERSON, counts, None)
        self.assertEqual([row.label for row in table.rows], ['0–14', '15–64', '65+'])
        self.assertEqual([column.label for column in table.columns], ['Male', 'Female'])
        self.assertEqual([[cell.count for cell in line] for line in table.cells], [[1, 3], [0, 0], [0, 2]])
        self.assertEqual([cell.row_percent for cell in table.cells[0]], [25.0, 75.0])
        self.assertEqual(table.cells[1][0].row_percent, None)
        self.assertEqual((table.row_totals, table.column_totals, table.total, table.missing), ((4, 0, 2), (1, 5), 6, 9))
        self.assertEqual(
            table.cells[2][1].drill.children,
            (InRange('age', 65.0, None, False, ViewWave()), InStates('gender', ('female',), ViewWave())),
        )

    def test_households_are_counted_only_when_every_concept_describes_them(self) -> None:
        self.assertIs(chart_unit(SIZE), Entity.HOUSEHOLD)
        self.assertIs(chart_unit(SIZE, replace(SIZE, key='rooms')), Entity.HOUSEHOLD)
        self.assertIs(chart_unit(SIZE, GENDER), Entity.PERSON)


class TallyAdapterTests(unittest.TestCase):
    connection = connect()
    concepts = build_concepts(connection)
    counts = DuckDbValueCounts(connection)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def test_household_unit_counts_distinct_link_households_of_the_people(self) -> None:
        persons = frozenset(
            int(row[0])
            for row in self.connection.execute(
                'SELECT pid FROM person_wave WHERE wave = 3 AND hhid IS NOT NULL ORDER BY pid LIMIT 400'
            ).fetchall()
        )
        plan = self.concepts.plan('household_residents', 3)
        tally = self.counts.tally((plan,), 3, persons, Entity.HOUSEHOLD)
        expected = self.connection.execute(
            'SELECT count(DISTINCT hhid) FROM person_wave WHERE wave = 3 AND pid IN (SELECT unnest($p::BIGINT[]))',
            {'p': sorted(persons)},
        ).fetchone()
        self.assertEqual(sum(tally.values()), expected[0] if expected else None)
        self.assertLess(sum(tally.values()), len(persons))
        sizes = self.connection.execute(
            'SELECT d.hhsizer, count(*) FROM (SELECT DISTINCT hhid FROM person_wave WHERE wave = 3 '
            'AND pid IN (SELECT unnest($p::BIGINT[]))) l JOIN household_derived d ON d.hhid = l.hhid AND d.wave = 3 '
            'WHERE d.hhsizer >= 0 GROUP BY ALL',
            {'p': sorted(persons)},
        ).fetchall()
        self.assertEqual(
            {(number(float(size)),): int(count) for size, count in sizes},
            {readings: count for readings, count in tally.items() if readings[0].missing is None},
        )

    def test_person_unit_reads_household_concepts_for_each_persons_household(self) -> None:
        persons = frozenset(
            int(row[0])
            for row in self.connection.execute(
                'SELECT pid FROM person_wave WHERE wave = 2 AND hhid IS NOT NULL ORDER BY pid LIMIT 50'
            ).fetchall()
        )
        plans = (self.concepts.plan('gender', 2), self.concepts.plan('household_residents', 2))
        tally = self.counts.tally(plans, 2, persons, Entity.PERSON)
        self.assertEqual(sum(tally.values()), len(persons))

    def test_uncollected_concepts_and_absent_records_are_missing(self) -> None:
        plan = self.concepts.plan('net_worth', 2)
        tally = self.counts.tally((plan,), 2, frozenset({314585}), Entity.PERSON)
        self.assertEqual(dict(tally), {(missing(MissingReason.NOT_COLLECTED),): 1})
        nobody = self.counts.tally((self.concepts.plan('age', 2),), 2, frozenset({1}), Entity.PERSON)
        self.assertEqual(dict(nobody), {})

    def test_households_cannot_be_counted_by_a_person_concept(self) -> None:
        with self.assertRaisesRegex(ValueError, 'person concept'):
            self.counts.tally((self.concepts.plan('age', 2),), 2, None, Entity.HOUSEHOLD)


class DistributionApiTests(unittest.TestCase):
    # Legacy overview chart title, new concept, and whether labels are expected to match too.
    LEGACY: ClassVar[list[tuple[str, str, bool]]] = [
        ('Age', 'age', True),
        ('Household resident count', 'household_residents', True),
        ('Monthly household income', 'household_income', True),
        ('Gender', 'gender', False),
        ('Employment', 'employment_status', False),
    ]
    SELECTIONS: ClassVar[list[str]] = [
        'wave=4',
        'wave=2&f=gender:male',
        'wave=1&f=age:20..30&f=employment_status:unemployed_strict',
        'wave=3&f=household_income:..<5000&f=race:african',
        'wave=2&gender=2&size_min=3',
    ]

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.app = create_app(Path(self.directory.name) / 'cohorts.sqlite')
        self.app.testing = True
        self.client = self.app.test_client()

    def chart(self, query: str) -> dict:
        response = self.client.get(f'/distribution?{query}', headers=JSON)
        self.assertEqual(response.status_code, 200, response.get_data(as_text=True))
        return response.get_json()

    def total(self, query: str) -> int:
        return self.client.get(f'/?{query}', headers=JSON).get_json()['data']['summary']['total']

    def assert_matches_legacy_charts(self, selection: str) -> None:
        legacy = {
            chart['title']: chart
            for chart in self.client.get(f'/?{selection}', headers=JSON).get_json()['data']['summary']['charts']
        }
        for title, concept, labels in self.LEGACY:
            with self.subTest(selection=selection, chart=title):
                new = self.chart(f'{selection}&concept={concept}')
                bars = new.get('buckets', new.get('bars'))
                old = [(bar['label'], bar['count']) for bar in legacy[title]['bars']]
                if labels:
                    self.assertEqual([(bar['label'], bar['count']) for bar in bars], old)
                    self.assertEqual(
                        [bar['filters'] for bar in bars], [bar['filters'] for bar in legacy[title]['bars']]
                    )
                else:
                    self.assertEqual([bar['count'] for bar in bars], [count for _, count in old])
        with self.subTest(selection=selection, chart='Interview outcome'):
            outcome = self.chart(f'{selection}&concept=interview_outcome')
            recorded = [bar['count'] for bar in legacy['Interview outcome']['bars'] if bar['label'] != 'Not recorded']
            self.assertEqual([bar['count'] for bar in outcome['bars']], recorded)

    def test_default_charts_match_the_legacy_overview(self) -> None:
        for selection in self.SELECTIONS:
            self.assert_matches_legacy_charts(selection)

    def test_charts_stay_within_the_active_saved_cohort(self) -> None:
        saved = self.client.post(
            '/saved-cohorts', data={'name': 'Charts', 'wave': '2', 'age_min': '20', 'age_max': '25'}, headers=JSON
        )
        self.assertEqual(saved.status_code, 200)
        self.assert_matches_legacy_charts('wave=3&f=gender:female')
        self.assertEqual(self.chart('wave=2&concept=age')['total'], self.total('wave=2'))

    def test_category_response(self) -> None:
        chart = self.chart('wave=2&concept=employment_status&f=age:20..30')
        self.assertEqual(set(chart), {'concept', 'kind', 'unit', 'total', 'bars', 'missing'})
        self.assertEqual((chart['concept'], chart['kind'], chart['unit']), ('employment_status', 'category', 'people'))
        self.assertEqual(
            [bar['label'] for bar in chart['bars']],
            ['Not economically active', 'Unemployed (discouraged)', 'Unemployed (strict)', 'Employed'],
        )
        bar = chart['bars'][2]
        self.assertEqual(set(bar), {'key', 'label', 'count', 'percent', 'filters'})
        self.assertEqual(
            (bar['key'], bar['filters']), ('unemployed_strict', ['age:20..30', 'employment_status:unemployed_strict'])
        )
        self.assertAlmostEqual(bar['percent'], 100 * bar['count'] / chart['total'])
        self.assertEqual(chart['total'], sum(bar['count'] for bar in chart['bars']))
        self.assertEqual(chart['total'] + sum(chart['missing'].values()), self.total('wave=2&f=age:20..30'))

    def test_number_response(self) -> None:
        chart = self.chart('wave=4&concept=household_income')
        self.assertEqual(set(chart), {'concept', 'kind', 'unit', 'total', 'buckets', 'missing', 'median'})
        self.assertEqual((chart['kind'], chart['unit']), ('money', 'households'))
        self.assertEqual(
            chart['buckets'][0],
            chart['buckets'][0]
            | {'minimum': 0, 'maximum': 2000, 'upper_inclusive': False, 'filters': ['household_income:0..<2000']},
        )
        self.assertEqual(
            (chart['buckets'][-1]['maximum'], chart['buckets'][-1]['filters']), (None, ['household_income:20000..'])
        )
        self.assertGreater(chart['median'], 0)
        hours = self.chart('wave=3&concept=weekly_work_hours')
        self.assertEqual(hours['buckets'][-1]['label'][-1], '+')
        self.assertEqual(hours['total'], sum(bucket['count'] for bucket in hours['buckets']))

    def test_crosstab_response(self) -> None:
        table = self.chart('wave=2&concept=employment_status&by=gender&f=age:20..30')
        self.assertEqual(
            set(table),
            {'concept', 'by', 'unit', 'rows', 'columns', 'cells', 'row_totals', 'column_totals', 'total', 'missing'},
        )
        self.assertEqual([column['key'] for column in table['columns']], ['male', 'female'])
        self.assertEqual(len(table['cells']), len(table['rows']))
        self.assertEqual(table['row_totals'], [sum(cell['count'] for cell in line) for line in table['cells']])
        self.assertEqual(table['total'], sum(table['column_totals']))
        self.assertEqual(
            table['cells'][2][1]['filters'], ['age:20..30', 'employment_status:unemployed_strict', 'gender:female']
        )
        single = self.chart('wave=2&concept=employment_status&f=age:20..30')
        # A row loses the people whose gender is missing, who are counted in `missing`.
        shortfall = [bar['count'] - total for bar, total in zip(single['bars'], table['row_totals'], strict=True)]
        self.assertTrue(all(gap >= 0 for gap in shortfall))
        self.assertLessEqual(sum(shortfall), table['missing'])
        households = self.chart('wave=2&concept=household_income&by=household_residents')
        self.assertEqual(households['unit'], 'households')

    def test_drill_down_filters_select_the_bar_count(self) -> None:
        for bar in self.chart('wave=2&concept=age&f=gender:male')['buckets']:
            with self.subTest(bar['label']):
                self.assertEqual(self.total('wave=2&' + '&'.join(f'f={text}' for text in bar['filters'])), bar['count'])
        cell = self.chart('wave=2&concept=employment_status&by=gender&f=age:20..30')['cells'][2][1]
        self.assertEqual(self.total('wave=2&' + '&'.join(f'f={text}' for text in cell['filters'])), cell['count'])
        for bucket in self.chart('wave=3&concept=household_income&f=race:white')['buckets']:
            with self.subTest(bucket['label']):
                query = 'wave=3&' + '&'.join(f'f={text}' for text in bucket['filters'])
                self.assertEqual(self.chart(f'{query}&concept=household_income')['total'], bucket['count'])

    def test_invalid_requests_are_400s_in_the_overview_error_shape(self) -> None:
        cases = {
            'wave=2': 'Choose a concept',
            'wave=2&concept=nope': "No concept is called 'nope'",
            'wave=2&concept=age&by=nope': "No concept is called 'nope'",
            'wave=9&concept=age': 'wave',
            'wave=2&concept=age&f=age:zz': 'age',
        }
        for query, message in cases.items():
            with self.subTest(query):
                response = self.client.get(f'/distribution?{query}', headers=JSON)
                self.assertEqual(response.status_code, 400)
                body = response.get_json()
                self.assertEqual(body['error']['status'], 400)
                self.assertIn(message, body['error']['message'])
        filtered = self.client.get('/distribution?wave=2&concept=age&f=gender:robot', headers=JSON).get_json()
        self.assertEqual(filtered['issues'][0]['concept'], 'gender')


if __name__ == '__main__':
    unittest.main()
