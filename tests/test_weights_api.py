"""`weights=` on the routes that apply it, on the real dataset (docs/design/phase7.md §2.2, §2.5, §3.3, §7 P7-W3).

Weighted shapes are checked against the P7-0 fixtures (whose synthetic values are not reproducible) and weighted
figures against the database. Unweighted responses are compared, byte for byte, with those the routes gave before
`weights` existed (tests/fixtures/phase7/unweighted_baseline.json).
"""

from collections.abc import Mapping
import hashlib
import json
from pathlib import Path
import tempfile
from typing import ClassVar
import unittest

from flask import Flask
from werkzeug.test import TestResponse

from explorer.app import create_app

type Json = dict[str, Json] | list[Json] | str | int | float | bool | None

FIXTURES = Path(__file__).parent / 'fixtures' / 'phase7'
JSON = {'Accept': 'application/json'}
# The real figures behind the design's examples (§2.1, §2.5): each wave's covered people, those left out, and the
# population they estimate.
WAVE_ONE = {'covered': 28226, 'uncovered': 2915, 'population': 49296223}
WAVE_TWO = {'covered': 29373, 'uncovered': 5843, 'population': 50771827}
PANEL_ONE_TO_FOUR = {'covered': 21702, 'uncovered': 9439, 'population': 45213459}
PANEL_MESSAGE = (
    "Panel weights follow the wave-1 population across waves and don't apply to a single-wave view. "
    'Use cross-sectional weights.'
)
FREE_KEYS = ('missing', 'missing_n')  # maps keyed by missing reason, which is data


def fixture(name: str) -> Json:
    loaded: Json = json.loads((FIXTURES / f'{name}.json').read_text(encoding='utf-8'))
    return loaded


def mapping(value: object) -> dict[str, Json]:
    assert isinstance(value, dict), value
    return value


def items(value: object) -> list[Json]:
    assert isinstance(value, list), value
    return value


def integer(value: object) -> int:
    assert isinstance(value, int) and not isinstance(value, bool), value
    return value


def real(value: object) -> float:
    assert isinstance(value, int | float) and not isinstance(value, bool), value
    return float(value)


def kind(value: Json) -> str:
    return 'number' if isinstance(value, int | float) and not isinstance(value, bool) else type(value).__name__


def conforms(real: Json, expected: Json, path: str = '') -> list[str]:
    """What differs in shape: dict keys, scalar kinds (None fits any), and list elements, each of which must match
    some fixture element."""
    if isinstance(expected, dict):
        if not isinstance(real, dict):
            return [f'{path}: {kind(real)}, expected an object']
        if path.endswith(FREE_KEYS):
            return []
        if set(real) != set(expected):
            return [f'{path}: keys {sorted(real)}, expected {sorted(expected)}']
        return [problem for key in real for problem in conforms(real[key], expected[key], f'{path}.{key}')]
    if isinstance(expected, list):
        if not isinstance(real, list):
            return [f'{path}: {kind(real)}, expected a list']
        return [
            f'{path}[{index}]: {item!r} fits no fixture element'
            for index, item in enumerate(real)
            if all(conforms(item, example, f'{path}[]') for example in expected)
        ]
    if real is None or expected is None:
        return []
    return [] if kind(real) == kind(expected) else [f'{path}: {kind(real)}, expected {kind(expected)}']


class WeightedRouteCase(unittest.TestCase):
    directory: ClassVar[tempfile.TemporaryDirectory[str]]
    app: ClassVar[Flask]

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.app = create_app(Path(cls.directory.name) / 'cohorts.sqlite')

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def fetch(self, path: str) -> TestResponse:
        return self.app.test_client().get(path, headers=JSON)

    def get(self, path: str) -> dict[str, Json]:
        response = self.fetch(path)
        self.assertEqual(200, response.status_code, response.get_data(as_text=True)[:300])
        return mapping(response.get_json())

    def refused(self, path: str, code: str, message: str | None = None) -> None:
        response = self.fetch(path)
        self.assertEqual(400, response.status_code, response.get_data(as_text=True)[:300])
        error = mapping(mapping(response.get_json())['error'])
        self.assertEqual((400, code), (error['status'], error['code']))
        if message is not None:
            self.assertEqual(message, error['message'])

    def assertWeighting(
        self, block: object, kind_: str, concept: str, wave: int, unit: str, figures: Mapping[str, int]
    ) -> None:
        self.assertEqual({'kind': kind_, 'concept': concept, 'wave': wave, 'unit': unit, **figures}, mapping(block))


class UnweightedUnchangedTests(WeightedRouteCase):
    def test_every_unweighted_response_is_byte_identical_to_the_one_before_weights(self) -> None:
        baseline = mapping(fixture('unweighted_baseline'))
        for path, expected in baseline.items():
            with self.subTest(path):
                response = self.fetch(path)
                body = response.get_data()
                if path.startswith('/attrition'):  # the one deliberate change: units are people and households
                    body = body.replace(b'"unit":"people"', b'"unit":"person"').replace(
                        b'"unit":"households"', b'"unit":"household"'
                    )
                self.assertEqual(expected, [response.status_code, hashlib.sha256(body).hexdigest()])

    def test_unweighted_responses_carry_no_weighting_except_the_attrition_null(self) -> None:
        for path in (
            '/?wave=2',
            '/distribution?concept=marital_status&wave=2',
            '/distribution?concept=gender&by=race&wave=1',
            '/trajectories?t=employment_status&wave=1&view=matrix',
        ):
            with self.subTest(path):
                self.assertNotIn('"weighting"', self.fetch(path).get_data(as_text=True))
        self.assertIsNone(self.get('/attrition?wave=1&at=4&a=gender')['weighting'])


class DistributionTests(WeightedRouteCase):
    def test_a_category_chart_is_weighted_by_the_waves_cross_sectional_weight(self) -> None:
        found = self.get('/distribution?concept=marital_status&wave=2&weights=cs')
        self.assertEqual([], conforms(found, fixture('distribution_weighted')))
        self.assertWeighting(found['weighting'], 'cs', 'household_weight', 2, 'people', WAVE_TWO)
        bars, missing, missing_n = items(found['bars']), mapping(found['missing']), mapping(found['missing_n'])
        self.assertEqual(WAVE_TWO['covered'], integer(found['n']) + sum(map(integer, missing_n.values())))
        self.assertEqual(integer(found['n']), sum(integer(mapping(bar)['n']) for bar in bars))
        self.assertLessEqual(
            abs(WAVE_TWO['population'] - integer(found['total']) - sum(map(integer, missing.values()))), len(bars) + 3
        )
        self.assertAlmostEqual(100, sum(real(mapping(bar)['percent']) for bar in bars))

    def test_a_household_chart_counts_households_by_their_weight(self) -> None:
        found = self.get('/distribution?concept=household_income&wave=1&weights=cs')
        weighting = mapping(found['weighting'])
        self.assertEqual(
            ('households', 'household_weight', 1), (weighting['unit'], weighting['concept'], weighting['wave'])
        )
        self.assertEqual('households', found['unit'])
        self.assertEqual(7296, weighting['covered'])
        self.assertLess(abs(integer(weighting['population']) - 13_960_000), 20_000)  # §2.1: about 14.0 million

    def test_a_number_chart_has_weighted_buckets_with_their_n(self) -> None:
        found = self.get('/distribution?concept=age&wave=2&weights=cs')
        buckets = [mapping(bucket) for bucket in items(found['buckets'])]
        self.assertTrue(all(isinstance(bucket['n'], int) for bucket in buckets))
        self.assertEqual(integer(found['n']), sum(integer(bucket['n']) for bucket in buckets))
        unweighted = self.get('/distribution?concept=age&wave=2')
        self.assertEqual(
            [bucket['label'] for bucket in items(unweighted['buckets'])], [bucket['label'] for bucket in buckets]
        )  # the axis is the same
        self.assertNotEqual(unweighted['median'], found['median'])
        self.assertIsInstance(found['quartiles'], list)

    def test_a_crosstab_carries_n_in_every_cell_and_total(self) -> None:
        found = self.get('/distribution?concept=marital_status&by=gender&wave=2&weights=cs')
        self.assertEqual([], conforms(found, fixture('crosstab_weighted')))
        cells = [[mapping(cell) for cell in items(line)] for line in items(found['cells'])]
        self.assertEqual(items(found['row_n']), [sum(integer(cell['n']) for cell in line) for line in cells])
        self.assertEqual(integer(found['n']), sum(integer(number) for number in items(found['row_n'])))
        self.assertEqual(integer(found['n']), sum(integer(number) for number in items(found['column_n'])))
        self.assertEqual(WAVE_TWO['covered'], integer(found['n']) + integer(found['missing_n']))
        self.assertWeighting(found['weighting'], 'cs', 'household_weight', 2, 'people', WAVE_TWO)

    def test_a_comparison_weights_both_sides(self) -> None:
        client = self.app.test_client()
        women = mapping(
            client.post(
                '/cohorts', json={'name': 'W', 'kind': 'snapshot', 'wave': 2, 'filters': ['gender:female']}
            ).get_json()
        )
        men = mapping(
            client.post(
                '/cohorts', json={'name': 'M', 'kind': 'snapshot', 'wave': 2, 'filters': ['gender:male']}
            ).get_json()
        )
        found = self.get(f'/distribution?concept=marital_status&wave=2&weights=cs&cohort={women["id"]}&vs={men["id"]}')
        side = mapping(mapping(found['compare'])['b_side'])
        a, b = mapping(found['weighting']), mapping(side['weighting'])
        self.assertEqual(('cs', 2, 'people'), (a['kind'], a['wave'], a['unit']))
        self.assertEqual(('cs', 2, 'people'), (b['kind'], b['wave'], b['unit']))
        self.assertGreater(integer(a['covered']) + integer(b['covered']), 0)
        self.assertEqual(len(items(side['counts'])), len(items(side['counts_n'])))
        self.assertEqual(integer(side['n']), sum(integer(number) for number in items(side['counts_n'])))
        crosstab = self.get(
            f'/distribution?concept=marital_status&by=gender&wave=2&weights=cs&cohort={women["id"]}&vs={men["id"]}'
        )
        other = mapping(mapping(crosstab['compare'])['b_side'])
        self.assertEqual(
            {
                'total',
                'cells',
                'row_totals',
                'column_totals',
                'missing',
                'row_n',
                'column_n',
                'n',
                'missing_n',
                'weighting',
            },
            set(other),
        )

    def test_panel_weights_do_not_describe_a_single_wave(self) -> None:
        for path in (
            '/distribution?concept=marital_status&wave=2&weights=panel',
            '/distribution?concept=marital_status&by=gender&wave=3&weights=panel',
            '/?wave=2&weights=panel',
        ):
            with self.subTest(path):
                self.refused(path, 'weights_unavailable', PANEL_MESSAGE)

    def test_any_other_weights_value_is_an_invalid_request(self) -> None:
        for value in ('', 'yes', 'CS', 'cs,panel'):
            with self.subTest(value):
                self.refused(
                    f'/distribution?concept=age&wave=2&weights={value}',
                    'invalid_request',
                    'weights must be cs or panel',
                )


class OverviewTests(WeightedRouteCase):
    def test_the_summary_estimates_the_population_and_its_households(self) -> None:
        for wave, figures, households in ((1, WAVE_ONE, 13_960_000), (2, WAVE_TWO, 13_940_000)):
            with self.subTest(wave=wave):
                found = self.get(f'/?wave={wave}&weights=cs')
                summary = mapping(mapping(found['data'])['summary'])
                self.assertEqual(figures['population'], mapping(summary['weighted'])['people'])
                self.assertLess(abs(integer(mapping(summary['weighted'])['households']) - households), 20_000)
                self.assertWeighting(found['weighting'], 'cs', 'household_weight', wave, 'people', figures)
                plain = mapping(self.get(f'/?wave={wave}')['data'])
                self.assertEqual(plain['people'], mapping(found['data'])['people'])  # the list is not weighted
                self.assertEqual({**mapping(plain['summary']), 'weighted': summary['weighted']}, summary)

    def test_a_filter_narrows_the_estimate(self) -> None:
        everyone = mapping(mapping(self.get('/?wave=2&weights=cs')['data'])['summary'])
        women = self.get('/?wave=2&weights=cs&f=gender:female')
        estimate = integer(mapping(mapping(mapping(women['data'])['summary'])['weighted'])['people'])
        self.assertLess(estimate, integer(mapping(everyone['weighted'])['people']))
        self.assertEqual(
            integer(mapping(women['weighting'])['covered']) + integer(mapping(women['weighting'])['uncovered']),
            mapping(mapping(women['data'])['summary'])['total'],
        )


class TrajectoryTests(WeightedRouteCase):
    def test_a_matrix_is_weighted_by_the_baseline_weight(self) -> None:
        found = self.get('/trajectories?t=household_income:bins=fixed&wave=1&weights=cs&view=matrix')
        self.assertEqual([], conforms(found, fixture('trajectories_matrix_weighted')))
        self.assertEqual((WAVE_ONE['population'], WAVE_ONE['covered']), (found['size'], found['n']))
        self.assertWeighting(found['weighting'], 'cs', 'household_weight', 1, 'people', WAVE_ONE)
        wave = mapping(items(found['waves'])[1])
        self.assertEqual(WAVE_ONE['covered'], sum(integer(number) for number in items(wave['n'])))
        self.assertLessEqual(abs(WAVE_ONE['population'] - sum(integer(number) for number in items(wave['counts']))), 8)
        matrix = mapping(found['matrix'])
        self.assertEqual(
            WAVE_ONE['covered'], sum(integer(number) for row in items(matrix['n']) for number in items(row))
        )

    def test_sankey_flows_gain_their_n(self) -> None:
        found = self.get('/trajectories?t=household_income:bins=fixed&wave=1&weights=cs&view=sankey')
        self.assertEqual([], conforms(found, fixture('trajectories_sankey_weighted')))
        self.assertTrue(all(len(items(flow)) == 5 for flow in items(found['flows'])))
        first = [flow for flow in items(found['flows']) if items(flow)[0] == 1]
        self.assertEqual(WAVE_ONE['covered'], sum(integer(items(flow)[4]) for flow in first))

    def test_dots_stay_unweighted_but_say_how_the_summary_is_weighted(self) -> None:
        found = self.get('/trajectories?t=employment_status&wave=1&weights=cs&view=dots')
        unweighted = self.get('/trajectories?t=employment_status&wave=1&view=dots')
        self.assertEqual(unweighted['dots'], found['dots'])
        self.assertEqual(WAVE_ONE['population'], found['size'])
        self.assertWeighting(found['weighting'], 'cs', 'household_weight', 1, 'people', WAVE_ONE)

    def test_a_panel_weight_is_the_end_waves_and_needs_baseline_one(self) -> None:
        found = self.get('/trajectories?t=employment_status&wave=1&weights=panel&view=matrix&from=1&to=4')
        self.assertWeighting(found['weighting'], 'panel', 'panel_weight', 4, 'people', PANEL_ONE_TO_FOUR)
        sankey = self.get('/trajectories?t=employment_status&wave=1&weights=panel&view=sankey')
        self.assertEqual(4, mapping(sankey['weighting'])['wave'])
        self.refused(
            '/trajectories?t=employment_status&wave=2&weights=panel&view=matrix',
            'weights_unavailable',
            'Panel weights describe the wave-1 population; follow a cohort from wave 1 to use them.',
        )

    def test_people_and_csv_ignore_weights(self) -> None:
        for path in ('/trajectories/people?t=employment_status&wave=1', '/trajectories.csv?t=employment_status&wave=1'):
            with self.subTest(path):
                self.assertEqual(self.fetch(path).get_data(), self.fetch(f'{path}&weights=panel').get_data())

    def test_a_weighted_comparison_is_refused_not_half_weighted(self) -> None:
        client = self.app.test_client()
        saved = mapping(
            client.post(
                '/cohorts', json={'name': 'T', 'kind': 'snapshot', 'wave': 1, 'filters': ['gender:male']}
            ).get_json()
        )
        self.refused(
            f'/trajectories?t=employment_status&wave=1&weights=cs&vs={saved["id"]}',
            'weights_unavailable',
            'Weights do not apply to a cohort comparison; choose one cohort or no weights.',
        )


class AttritionTests(WeightedRouteCase):
    def test_weighted_attrition_estimates_every_class_with_its_n(self) -> None:
        found = self.get('/attrition?wave=1&at=4&weights=cs')
        self.assertEqual(
            [], conforms(found, {**mapping(fixture('attrition_weighted'))}), 'shape differs from the weighted fixture'
        )
        self.assertWeighting(found['weighting'], 'cs', 'household_weight', 1, 'people', WAVE_ONE)
        self.assertEqual((WAVE_ONE['population'], WAVE_ONE['covered']), (found['size'], found['size_n']))
        for wave in items(found['waves']):
            wave = mapping(wave)
            self.assertEqual(len(items(wave['counts'])), len(items(wave['n'])))
            self.assertEqual(WAVE_ONE['covered'], sum(integer(number) for number in items(wave['n'])))
        for comparison in items(found['comparisons']):
            comparison = mapping(comparison)
            self.assertIn(comparison['unit'], ('people', 'households'))
            for row in items(comparison['rows']):
                row = mapping(row)
                self.assertEqual(2, len(items(row['n'])))

    def test_the_weighted_attrition_rate_is_the_weighted_share(self) -> None:
        found = self.get('/attrition?wave=1&at=4&weights=cs&a=gender')
        last = mapping(items(found['waves'])[-1])
        retained, attrited = integer(items(last['counts'])[0]), integer(items(last['counts'])[1])
        self.assertAlmostEqual(100 * attrited / (retained + attrited), real(found['rate']), places=3)

    def test_units_are_people_and_households(self) -> None:
        found = self.get('/attrition?wave=1&at=4')
        self.assertEqual({'people', 'households'}, {mapping(item)['unit'] for item in items(found['comparisons'])})

    def test_panel_weights_cannot_describe_who_left(self) -> None:
        self.refused(
            '/attrition?wave=1&at=4&weights=panel',
            'weights_unavailable',
            "Panel weights exist only for people who stayed in the panel, so they can't describe who left. "
            'Use cross-sectional weights.',
        )

    def test_a_bad_value_is_an_invalid_request(self) -> None:
        self.refused('/attrition?wave=1&at=4&weights=all', 'invalid_request', 'weights must be cs or panel')


class TimelineDetailTests(WeightedRouteCase):
    PATH = '/people/314585/timeline?wave=2&cell=household_income'

    def test_the_detail_card_is_weighted_at_the_viewed_wave(self) -> None:
        found = mapping(mapping(self.get(f'{self.PATH}&weights=cs')['detail'])['card'])
        plain = mapping(mapping(self.get(self.PATH)['detail'])['card'])
        self.assertEqual({*plain, 'n', 'weighting'}, set(found))
        weighting = mapping(found['weighting'])
        self.assertEqual(
            ('cs', 'household_weight', 2, 'households'),
            tuple(weighting[key] for key in ('kind', 'concept', 'wave', 'unit')),
        )
        self.assertEqual(found['n'], weighting['covered'])
        self.assertLess(abs(integer(found['total']) - 13_940_000), 20_000)  # households of wave 2, in people's shoes
        self.assertEqual(plain['raw'], found['raw'])

    def test_a_panel_weight_is_refused(self) -> None:
        self.refused(f'{self.PATH}&weights=panel', 'weights_unavailable', PANEL_MESSAGE)

    def test_no_card_requested_no_weighting_needed(self) -> None:
        found = self.get('/people/314585/timeline?wave=2&weights=cs')
        self.assertIsNone(found['detail'])


if __name__ == '__main__':
    unittest.main()
