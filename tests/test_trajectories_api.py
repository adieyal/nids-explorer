"""The trajectory routes and the person timeline on the real dataset: payload shape against the PR 0 fixtures, the
cohort each request reads, and the error codes (docs/design/phase3.md §4.2–4.7)."""

from collections import Counter
import json
from pathlib import Path
import sqlite3
import tempfile
from typing import ClassVar
import unittest

from flask import Flask

from explorer.app import create_app

type Json = dict[str, Json] | list[Json] | str | int | float | bool | None

FIXTURES = Path(__file__).parent / 'fixtures' / 'trajectories'
DECEASED_PID = 301052  # interviewed in wave 1, recorded deceased in waves 2-4
AUTOMATIC = 'adult.a_unemprv'
FREE_KEYS = ('missing', 'concepts')  # maps whose keys are data, not part of the shape


def fixture(name: str) -> Json:
    loaded: Json = json.loads((FIXTURES / f'{name}.json').read_text(encoding='utf-8'))
    return loaded


def kind(value: Json) -> str:
    return 'number' if isinstance(value, int | float) and not isinstance(value, bool) else type(value).__name__


def conforms(real: Json, expected: Json, path: str = '') -> list[str]:
    """What differs in shape: dict keys, scalar kinds, and list elements, each of which must match some fixture
    element. Values of the FREE_KEYS maps may be anything the fixture's values are."""
    if isinstance(expected, dict):
        if not isinstance(real, dict):
            return [f'{path}: {kind(real)}, expected an object']
        if path.endswith(FREE_KEYS):
            return [
                f'{path}: {value!r} fits no fixture value'
                for value in real.values()
                if all(conforms(value, example, f'{path}/value') for example in expected.values())
            ]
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
    return [] if kind(real) == kind(expected) else [f'{path}: {kind(real)}, expected {kind(expected)}']


class TrajectoryRouteCase(unittest.TestCase):
    directory: ClassVar[tempfile.TemporaryDirectory[str]]
    store: ClassVar[Path]
    app: ClassVar[Flask]

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.store = Path(cls.directory.name) / 'cohorts.sqlite'
        app = create_app(cls.store)
        app.testing = True
        cls.app = app

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def get(self, url: str, status: int = 200) -> Json:
        response = self.app.test_client().get(url)
        self.assertEqual(status, response.status_code, f'{url}: {response.get_data(as_text=True)[:200]}')
        payload: Json = response.get_json()
        return payload

    def error(self, url: str, status: int) -> str:
        payload = self.get(url, status)
        assert isinstance(payload, dict)
        error = payload['error']
        assert isinstance(error, dict)
        self.assertEqual(status, error['status'])
        message = error['message']
        assert isinstance(message, str)
        return message


def mapping(value: Json) -> dict[str, Json]:
    assert isinstance(value, dict)
    return value


def items(value: Json) -> list[Json]:
    assert isinstance(value, list)
    return value


def number(value: Json) -> int:
    assert isinstance(value, int) and not isinstance(value, bool)
    return value


class TrajectoryTests(TrajectoryRouteCase):
    # The fixtures' cohort: money bins, wave-1 baseline, people aged 15 to 64.
    query = 'wave=1&t=household_income&f=age:15..64'

    def test_each_view_has_the_fixture_shape(self) -> None:
        for view, name in (('dots', 'dots'), ('matrix', 'matrix'), ('sankey', 'sankey')):
            with self.subTest(view=view):
                payload = self.get(f'/trajectories?{self.query}&view={view}')
                self.assertEqual([], conforms(payload, fixture(name)))

    def test_a_request_sends_one_view_and_the_views_share_one_header(self) -> None:
        payloads = {
            view: mapping(self.get(f'/trajectories?{self.query}&view={view}')) for view in ('dots', 'matrix', 'sankey')
        }
        blocks = {'dots', 'matrix', 'flows'}
        self.assertEqual({'dots'}, blocks & payloads['dots'].keys())
        self.assertEqual({'matrix'}, blocks & payloads['matrix'].keys())
        self.assertEqual({'flows'}, blocks & payloads['sankey'].keys())
        headers = [{key: value for key, value in payload.items() if key not in blocks} for payload in payloads.values()]
        self.assertEqual(headers[0], headers[1])
        self.assertEqual(headers[0], headers[2])
        self.assertEqual(['age:15..64'], headers[0]['filters'])
        self.assertEqual('fixed', headers[0]['binning'])

    def test_counts_paths_matrix_and_flows_agree(self) -> None:
        dots = mapping(self.get(f'/trajectories?{self.query}'))
        size = number(dots['size'])
        states = items(dots['states'])
        paths = [[number(cell) for cell in items(path)] for path in items(mapping(dots['dots'])['paths'])]
        self.assertEqual(size, sum(path[4] for path in paths))
        self.assertEqual(sorted((path[4] for path in paths), reverse=True), [path[4] for path in paths])
        for wave in mapping_waves(dots):
            counts = [number(count) for count in items(wave['counts'])]
            self.assertEqual(len(states), len(counts))
            self.assertEqual(size, sum(counts))
            rebuilt = Counter[int]()
            for path in paths:
                rebuilt[path[number(wave['wave']) - 1]] += path[4]
            self.assertEqual(counts, [rebuilt[index] for index in range(len(states))])
        matrix = mapping(mapping(self.get(f'/trajectories?{self.query}&view=matrix&from=2&to=4'))['matrix'])
        self.assertEqual((2, 4), (matrix['from'], matrix['to']))
        built = [[0] * len(states) for _ in states]
        for path in paths:
            built[path[1]][path[3]] += path[4]
        self.assertEqual(built, matrix['counts'])
        flows = [
            [number(cell) for cell in items(flow)]
            for flow in items(mapping(self.get(f'/trajectories?{self.query}&view=sankey'))['flows'])
        ]
        tally = Counter[tuple[int, int, int]]()
        for path in paths:
            for first in (1, 2, 3):
                tally[first, path[first - 1], path[first]] += path[4]
        self.assertEqual(sorted([*key, count] for key, count in tally.items()), flows)

    def test_defaults_are_employment_status_dots_and_the_baseline_pair(self) -> None:
        payload = mapping(self.get('/trajectories?wave=1'))
        self.assertEqual(
            ('employment_status', None, 1), (payload['concept'], payload['binning'], payload['baseline_wave'])
        )
        self.assertIn('dots', payload)
        self.assertEqual((1, 2), pair(self.get('/trajectories?wave=1&view=matrix')))
        self.assertEqual((3, 4), pair(self.get('/trajectories?wave=4&view=matrix')))
        self.assertEqual((2, 3), pair(self.get('/trajectories?wave=1&view=matrix&from=2')))
        self.assertEqual((1, 4), pair(self.get('/trajectories?wave=1&view=matrix&to=4')))

    def test_binning_modes_and_category_folding(self) -> None:
        wave_mode = mapping(self.get('/trajectories?wave=1&t=age:bins=wave'))
        self.assertEqual('wave', wave_mode['binning'])
        quintiles = [mapping(state) for state in items(wave_mode['states'])[:5]]
        self.assertEqual(['q1', 'q2', 'q3', 'q4', 'q5'], [state['key'] for state in quintiles])
        self.assertTrue(all(len(items(state['bounds'])) == 4 for state in quintiles))
        baseline = mapping(self.get('/trajectories?wave=1&t=age:bins=baseline'))
        self.assertEqual('baseline', baseline['binning'])
        folded = mapping(self.get('/trajectories?wave=1&t=highest_education'))
        other = next(mapping(state) for state in items(folded['states']) if mapping(state)['kind'] == 'other')
        self.assertEqual('*other', other['key'])
        self.assertEqual('Other', other['label'])
        self.assertTrue(other['members'])
        self.assertLessEqual(len(items(folded['states'])), 8 + 3)

    def test_filters_and_a_saved_cohort_select_the_cohort_as_cohort_does(self) -> None:
        client = self.app.test_client()
        everyone = number(mapping(self.get('/trajectories?wave=1'))['size'])
        young = number(mapping(self.get('/trajectories?wave=1&f=age:15..24'))['size'])
        legacy = client.get('/cohort?wave=1&f=age:15..24').get_json()['data']['history']['size']
        self.assertEqual(legacy, young)
        self.assertLess(young, everyone)
        saved = client.post(
            '/cohorts', json={'wave': 1, 'filters': ['age:15..24'], 'name': 'Young', 'kind': 'snapshot'}
        )
        identifier = saved.get_json()['id']
        for url in (
            f'/trajectories?wave=1&cohort={identifier}',
            f'/trajectories/people?wave=1&cohort={identifier}',
        ):
            response = self.app.test_client().get(url)
            self.assertEqual(200, response.status_code)
        sized = mapping(self.get(f'/trajectories?cohort={identifier}'))
        self.assertEqual((young, 1), (sized['size'], sized['baseline_wave']))
        self.assertEqual(young, mapping(self.get(f'/trajectories/people?cohort={identifier}'))['total'])

    def test_an_empty_cohort_is_an_empty_trajectory(self) -> None:
        payload = mapping(self.get('/trajectories?wave=1&f=age:200..300'))
        self.assertEqual(0, payload['size'])
        self.assertEqual([], mapping(payload['dots'])['paths'])

    def test_bad_requests_are_400_and_unknown_concepts_404(self) -> None:
        for url in (
            '/trajectories?t=',
            '/trajectories?t=:bins=wave',
            '/trajectories?t=age:bins=nope',
            '/trajectories?t=age:bins',
            '/trajectories?t=age:colour=red',
            '/trajectories?t=employment_status:bins=wave',  # a category cannot be binned
            '/trajectories?t=household_spending:bins=fixed',  # no fixed buckets
            '/trajectories?view=network',
            '/trajectories?view=matrix&from=3&to=3',
            '/trajectories?view=matrix&from=3&to=2',
            '/trajectories?view=matrix&from=0',
            '/trajectories?view=matrix&to=5',
            '/trajectories?view=matrix&from=one',
            '/trajectories?f=nonsense',
            '/trajectories/people?at=1',
            '/trajectories/people?at=:employed',
            '/trajectories/people?at=x:employed',
            '/trajectories/people?at=1:employed&at=1:unemployed_strict',
            '/trajectories/people?at=9:employed',
            '/trajectories/people?at=1:no_such_state',
            '/trajectories/people?page=0',
            '/trajectories/people?page=abc',
            '/trajectories/people?pid=-3',
            '/trajectories.csv?t=age:bins=nope',
        ):
            with self.subTest(url=url):
                self.assertTrue(self.error(url, 400))
        for url in (
            '/trajectories?t=no_such_concept',
            '/trajectories/people?t=no_such_concept',
            '/trajectories.csv?t=nope',
        ):
            with self.subTest(url=url):
                self.assertIn('no_such_concept' if 'no_such' in url else 'nope', self.error(url, 404))


def mapping_waves(payload: dict[str, Json]) -> list[dict[str, Json]]:
    return [mapping(wave) for wave in items(payload['waves'])]


def pair(payload: Json) -> tuple[int, int]:
    block = mapping(mapping(payload)['matrix'])
    return number(block['from']), number(block['to'])


class PeopleTests(TrajectoryRouteCase):
    base = 'wave=1&f=age:15..64&t=household_income'

    def paths(self) -> dict[tuple[int, ...], int]:
        dots = mapping(self.get(f'/trajectories?{self.base}'))
        rows = [[number(cell) for cell in items(path)] for path in items(mapping(dots['dots'])['paths'])]
        return {tuple(row[:4]): row[4] for row in rows}

    def test_page_has_the_fixture_shape_and_matches_the_selection(self) -> None:
        paths = self.paths()
        payload = mapping(self.get(f'/trajectories/people?{self.base}&at=1:0..<2000&at=2:2000..<5000&page=2'))
        self.assertEqual([], conforms(payload, fixture('people')))
        selected = sum(count for path, count in paths.items() if path[:2] == (0, 1))
        self.assertEqual(selected, payload['total'])
        self.assertEqual(-(-selected // 40), payload['pages'])
        self.assertEqual(2, payload['page'])
        rows = items(payload['people'])
        self.assertEqual(40, len(rows))
        pids = [number(items(row)[0]) for row in rows]
        self.assertEqual(sorted(set(pids)), pids)
        for row in rows:
            path = tuple(number(cell) for cell in items(items(row)[1]))
            self.assertEqual((0, 1), path[:2])
            self.assertIn(path, paths)

    def test_pages_are_disjoint_and_a_page_past_the_end_is_the_last(self) -> None:
        url = f'/trajectories/people?{self.base}&at=1:0..<2000&at=2:0..<2000'
        first, second = mapping(self.get(url)), mapping(self.get(f'{url}&page=2'))
        self.assertFalse(
            {items(row)[0] for row in items(first['people'])} & {items(row)[0] for row in items(second['people'])}
        )
        last = mapping(self.get(f'{url}&page=100000'))
        self.assertEqual(last['pages'], last['page'])
        self.assertTrue(items(last['people']))

    def test_no_selection_lists_the_whole_cohort(self) -> None:
        payload = mapping(self.get(f'/trajectories/people?{self.base}'))
        self.assertEqual(sum(self.paths().values()), payload['total'])

    def test_a_person_is_a_selection_of_one_or_none(self) -> None:
        first = items(mapping(self.get(f'/trajectories/people?{self.base}'))['people'])[0]
        pid = items(first)[0]
        traced = mapping(self.get(f'/trajectories/people?{self.base}&pid={pid}'))
        self.assertEqual((1, 1, 1), (traced['total'], traced['page'], traced['pages']))
        self.assertEqual([first], traced['people'])
        absent = mapping(self.get(f'/trajectories/people?{self.base}&pid=1'))
        self.assertEqual((0, 1, 1, []), (absent['total'], absent['page'], absent['pages'], absent['people']))
        both = mapping(self.get(f'/trajectories/people?{self.base}&pid={pid}&at=1:20000..'))
        self.assertEqual(0, both['total'])


class ExportTests(TrajectoryRouteCase):
    def test_csv_streams_every_member_and_wave(self) -> None:
        response = self.app.test_client().get('/trajectories.csv?wave=1&f=age:15..24&t=highest_education')
        self.assertEqual(200, response.status_code)
        self.assertTrue(response.is_streamed)
        self.assertEqual('text/csv', response.mimetype)
        self.assertEqual('no-store', response.headers['Cache-Control'])
        self.assertIn('attachment; filename=', response.headers['Content-Disposition'])
        text = response.get_data(as_text=True)
        self.assertTrue(text.startswith('\ufeff'))
        lines = text.removeprefix('\ufeff').splitlines()
        self.assertEqual('baseline_wave,pid,wave,state,state_label', lines[0])
        size = number(mapping(self.get('/trajectories?wave=1&f=age:15..24&t=highest_education'))['size'])
        self.assertEqual(4 * size, len(lines) - 1)
        rows = [line.split(',') for line in lines[1:]]
        self.assertEqual({'1'}, {row[0] for row in rows})
        self.assertEqual(['1', '2', '3', '4'], [row[2] for row in rows[:4]])
        pids = [int(row[1]) for row in rows[::4]]
        self.assertEqual(sorted(set(pids)), pids)
        labels = {row[3]: row[4] for row in rows}
        self.assertEqual('Recorded deceased', labels['*deceased'])
        self.assertEqual('Not recorded', labels['*missing'])
        self.assertEqual('Other', labels['*other'])


class TimelineTests(TrajectoryRouteCase):
    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        client = cls.app.test_client()
        mine = client.post('/domains', json={'name': 'Mine', 'concepts': ['household_income', AUTOMATIC]})
        cls.mine: str = mine.get_json()['id']
        # A concept removed after a domain was saved: only a stored domain can name one.
        with sqlite3.connect(cls.store) as connection:
            connection.execute(
                'INSERT INTO domains (name, concepts) VALUES (?, ?)', ('Old', json.dumps(['household_income', 'gone']))
            )
        cls.old: str = next(entry['id'] for entry in client.get('/domains').get_json() if entry['name'] == 'Old')

    def test_timeline_has_the_fixture_shape(self) -> None:
        payload = mapping(self.get(f'/people/{DECEASED_PID}/timeline?domain={self.mine}&cell=household_income&wave=1'))
        self.assertEqual([], conforms(payload, fixture('timeline')))
        self.assertEqual((DECEASED_PID, self.mine), (payload['pid'], payload['domain']))

    def test_header_rows_first_cells_null_where_not_observed_and_cell_kinds(self) -> None:
        payload = mapping(self.get(f'/people/{DECEASED_PID}/timeline?domain={self.mine}'))
        waves = [mapping(wave) for wave in items(payload['waves'])]
        self.assertEqual([1, 2, 3, 4], [wave['wave'] for wave in waves])
        self.assertEqual(['observed', 'deceased', 'deceased', 'deceased'], [wave['status'] for wave in waves])
        rows = [mapping(row) for row in items(payload['rows'])]
        self.assertEqual(['interview_outcome', 'age', 'household_income', AUTOMATIC], [row['concept'] for row in rows])
        for row in rows:
            cells = items(row['cells'])
            self.assertEqual([None] * 3, cells[1:])
        self.assertEqual('interviewed', items(rows[0]['cells'])[0])
        self.assertIsInstance(items(rows[1]['cells'])[0], int | float)
        self.assertIsNone(payload['detail'])

    def test_automatic_concepts_are_described_and_curated_ones_are_not(self) -> None:
        payload = mapping(self.get(f'/people/{DECEASED_PID}/timeline?domain={self.mine}'))
        concepts = mapping(payload['concepts'])
        self.assertEqual({AUTOMATIC}, set(concepts))
        self.assertEqual({'title', 'kind', 'unit', 'states'}, set(mapping(concepts[AUTOMATIC])))
        self.assertEqual('category', mapping(concepts[AUTOMATIC])['kind'])
        self.assertTrue(items(mapping(concepts[AUTOMATIC])['states']))

    def test_a_removed_concept_is_a_removed_row(self) -> None:
        payload = mapping(self.get(f'/people/{DECEASED_PID}/timeline?domain={self.old}'))
        rows = [mapping(row) for row in items(payload['rows'])]
        self.assertEqual({'concept': 'gone', 'removed': True}, rows[-1])
        self.assertEqual({}, payload['concepts'])
        detail = mapping(self.get(f'/people/{DECEASED_PID}/timeline?domain={self.old}&cell=gone'))
        self.assertIsNone(detail['detail'])

    def test_detail_reads_the_selected_wave_and_the_household_of_that_wave(self) -> None:
        payload = mapping(self.get(f'/people/{DECEASED_PID}/timeline?domain={self.mine}&cell=household_income&wave=1'))
        detail = mapping(payload['detail'])
        card = mapping(detail['card'])
        self.assertEqual('household_income', card['indicator_id'])
        self.assertTrue(card['available'])
        self.assertEqual('Monthly household income', mapping(detail['indicator'])['title'])
        automatic = mapping(self.get(f'/people/{DECEASED_PID}/timeline?domain={self.mine}&cell={AUTOMATIC}&wave=1'))
        self.assertEqual(AUTOMATIC, mapping(mapping(automatic['detail'])['card'])['indicator_id'])

    def test_errors(self) -> None:
        self.assertIn('no record', self.error('/people/1/timeline', 404))
        self.assertTrue(self.error(f'/people/{DECEASED_PID}/timeline?domain=nope', 404))
        self.assertTrue(self.error(f'/people/{DECEASED_PID}/timeline?cell=nope', 400))
        self.assertTrue(self.error(f'/people/{DECEASED_PID}/timeline?wave=9&cell=household_income', 400))


class CatalogueTests(TrajectoryRouteCase):
    def test_catalogue_labels_the_three_special_states(self) -> None:
        client = self.app.test_client()
        catalogue = client.get(client.get('/metadata').get_json()['url']).get_json()
        self.assertEqual(
            {'*missing': 'Not recorded', '*deceased': 'Recorded deceased', '*no_evidence': 'No wave evidence'},
            catalogue['trajectory_states'],
        )
        self.assertIn('states', catalogue)  # kept until the legacy /cohort page is removed (PR E)


if __name__ == '__main__':
    unittest.main()
