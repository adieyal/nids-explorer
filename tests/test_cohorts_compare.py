"""`vs=` and the compare envelope on `/distribution`, `/` and `/trajectories` (docs/design/phase4.md §5)."""

from collections.abc import Mapping
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from explorer.app import create_app

JSON = {'Accept': 'application/json'}
MISSING_CONCEPT = '{"kind":"in","concept":"no_such_concept","states":["x"],"at":"view"}'
type Body = dict[str, object]


def body(response: TestResponse) -> Body:
    payload = response.get_json()
    assert isinstance(payload, dict), response.data[:200]
    return payload


def as_dict(value: object) -> Mapping[str, object]:
    assert isinstance(value, dict)
    return value


def as_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def as_int(value: object) -> int:
    assert isinstance(value, int)
    return value


class CompareRouteTests(unittest.TestCase):
    client: FlaskClient
    store: Path
    women: Body
    men: Body
    young: Body

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.store = Path(cls.directory.name) / 'cohorts.sqlite'
        cls.client = create_app(cls.store).test_client()
        cls.women = cls.create('Women', 'dynamic', ('gender:female',))
        cls.men = cls.create('Men', 'snapshot', ('gender:male',))
        cls.young = cls.create('Young', 'dynamic', ('age:15..24',))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    @classmethod
    def create(cls, name: str, kind: str, filters: tuple[str, ...]) -> Body:
        response = cls.client.post('/cohorts', json={'name': name, 'kind': kind, 'wave': 2, 'filters': filters})
        assert response.status_code == 201, response.get_json()
        return body(response)

    def get(self, path: str) -> Body:
        response = self.client.get(path, headers=JSON)
        self.assertEqual(response.status_code, 200, response.get_json())
        return body(response)

    def ref(self, cohort: Body) -> Body:
        return {key: cohort[key] for key in ('id', 'name', 'kind', 'version')}

    def test_a_category_chart_compares_on_shared_bars(self) -> None:
        alone = self.get(f'/distribution?concept=gender&wave=2&cohort={self.women["id"]}')
        found = self.get(f'/distribution?concept=gender&wave=2&cohort={self.women["id"]}&vs={self.men["id"]}')
        compare = as_dict(found.pop('compare'))
        self.assertEqual((compare['a'], compare['b']), (self.ref(self.women), self.ref(self.men)))
        side = as_dict(compare['b_side'])
        self.assertEqual(sorted(side), ['counts', 'missing', 'percents', 'total'])  # no median for a category
        bars = {as_dict(bar)['key']: as_dict(bar) for bar in as_list(found['bars'])}
        self.assertEqual(list(bars), ['male', 'female'])  # side A gains the bar only B holds
        self.assertEqual((bars['male']['count'], bars['female']['count']), (0, self.women['count']))
        self.assertEqual(side['counts'], [self.men['count'], 0])
        self.assertEqual((side['total'], side['percents']), (self.men['count'], [100.0, 0.0]))
        self.assertEqual(found['total'], alone['total'])
        self.assertNotIn('filters', str(side))  # drill-downs belong to the axis

    def test_filters_narrow_both_sides_and_number_charts_share_buckets(self) -> None:
        query = f'concept=age&wave=2&f=age:15..24&cohort={self.women["id"]}&vs={self.men["id"]}'
        found = self.get(f'/distribution?{query}')
        side = as_dict(as_dict(found['compare'])['b_side'])
        self.assertEqual(sorted(side), ['counts', 'median', 'missing', 'percents', 'total'])
        self.assertEqual(len(as_list(side['counts'])), len(as_list(found['buckets'])))
        men = self.get('/members?wave=2&f=gender:male&f=age:15..24&size=0')
        women = self.get('/members?wave=2&f=gender:female&f=age:15..24&size=0')
        self.assertEqual(side['total'], men['total'])
        self.assertEqual(found['total'], women['total'])
        median = side['median']
        assert isinstance(median, int | float)
        self.assertTrue(15 <= median <= 24)

    def test_the_entire_dataset_against_a_cohort(self) -> None:
        alone = self.get('/distribution?concept=gender&wave=2')
        found = self.get(f'/distribution?concept=gender&wave=2&vs={self.women["id"]}')
        compare = as_dict(found.pop('compare'))
        self.assertIsNone(compare['a'])
        self.assertEqual(found, alone)
        self.assertEqual(as_dict(compare['b_side'])['total'], self.women['count'])

    def test_a_cohort_against_itself_gives_identical_sides(self) -> None:
        found = self.get(f'/distribution?concept=age&wave=2&cohort={self.young["id"]}&vs={self.young["id"]}')
        side = as_dict(as_dict(found['compare'])['b_side'])
        self.assertEqual(side['counts'], [as_dict(bucket)['count'] for bucket in as_list(found['buckets'])])
        self.assertEqual(side['total'], found['total'])

    def test_a_crosstab_compares_on_shared_rows_and_columns(self) -> None:
        query = f'concept=gender&by=age&wave=2&cohort={self.women["id"]}&vs={self.men["id"]}'
        found = self.get(f'/distribution?{query}')
        side = as_dict(as_dict(found['compare'])['b_side'])
        self.assertEqual(sorted(side), ['cells', 'column_totals', 'missing', 'row_totals', 'total'])
        rows, columns = as_list(found['rows']), as_list(found['columns'])
        self.assertEqual([as_dict(row)['key'] for row in rows], ['male', 'female'])
        cells = as_list(side['cells'])
        self.assertEqual(len(cells), len(rows))
        self.assertTrue(all(len(as_list(line)) == len(columns) for line in cells))
        self.assertEqual(sorted(as_dict(as_list(cells[0])[0])), ['count', 'row_percent'])
        self.assertEqual(as_list(side['row_totals'])[1], 0)
        self.assertEqual(sum(as_int(total) for total in as_list(side['column_totals'])), side['total'])

    def test_the_overview_compares_its_summary_cards(self) -> None:
        alone = self.get(f'/?wave=2&cohort={self.women["id"]}')
        found = self.get(f'/?wave=2&cohort={self.women["id"]}&vs={self.young["id"]}&f=age:20..30')
        compare = as_dict(found['compare'])
        self.assertEqual((compare['a'], compare['b']), (self.ref(self.women), self.ref(self.young)))
        summary = as_dict(as_dict(compare['b_side'])['summary'])
        self.assertEqual(sorted(summary), sorted(as_dict(as_dict(alone['data'])['summary'])))
        both = self.get('/members?wave=2&f=age:15..24&f=age:20..30&size=0')
        self.assertEqual(summary['total'], both['total'])
        self.assertNotIn('compare', alone)

    def test_trajectories_compare_on_one_state_space(self) -> None:
        for view, block in (('dots', 'dots'), ('matrix', 'matrix'), ('sankey', 'flows')):
            with self.subTest(view=view):
                path = f'/trajectories?view={view}&cohort={self.women["id"]}&vs={self.young["id"]}'
                found = self.get(path)
                compare = as_dict(found['compare'])
                self.assertEqual((compare['a'], compare['b']), (self.ref(self.women), self.ref(self.young)))
                side = as_dict(compare['b_side'])
                self.assertEqual(sorted(side), sorted([block, 'size', 'waves']))
                self.assertEqual((found['size'], side['size']), (self.women['count'], self.young['count']))
                states = len(as_list(found['states']))
                for wave in as_list(side['waves']):
                    self.assertEqual(len(as_list(as_dict(wave)['counts'])), states)
                    self.assertEqual(sum(as_int(count) for count in as_list(as_dict(wave)['counts'])), side['size'])
        alone = self.get(f'/trajectories?cohort={self.women["id"]}')
        found = self.get(f'/trajectories?cohort={self.women["id"]}&vs={self.women["id"]}')
        self.assertEqual(as_dict(as_dict(found['compare'])['b_side'])['dots'], found['dots'])
        found.pop('compare')
        self.assertEqual(found, alone)

    def test_number_trajectories_bin_over_both_cohorts(self) -> None:
        path = f'/trajectories?t=age:bins=baseline&cohort={self.young["id"]}&vs={self.men["id"]}'
        found = self.get(path)
        alone = self.get(f'/trajectories?t=age:bins=baseline&cohort={self.young["id"]}')
        self.assertNotEqual(found['states'], alone['states'])  # quintiles of both cohorts' ages, not the young alone
        self.assertEqual(found['size'], alone['size'])

    def test_an_unknown_or_invalid_vs_is_404_or_409_on_comparable_endpoints_only(self) -> None:
        broken = self.create('Broken', 'dynamic', ('gender:female',))
        with closing(sqlite3.connect(self.store)) as connection:
            connection.execute(
                'UPDATE cohort_version SET predicate = ? WHERE cohort_id = ?', [MISSING_CONCEPT, broken['id']]
            )
            connection.commit()
        try:
            for path in ('/distribution?concept=gender&wave=2', '/?wave=2', '/trajectories'):
                with self.subTest(path=path):
                    joiner = '&' if '?' in path else '?'
                    gone = self.client.get(f'{path}{joiner}vs=gone', headers=JSON)
                    self.assertEqual((gone.status_code, as_dict(body(gone)['error'])['cohort']), (404, 'gone'))
                    invalid = self.client.get(f'{path}{joiner}vs={broken["id"]}', headers=JSON)
                    self.assertEqual(as_dict(body(invalid)['error'])['code'], 'cohort_invalid')
            for path in ('/members?wave=2&size=0&vs=gone', '/people/314585?vs=gone', '/trajectories/people?vs=gone'):
                with self.subTest(path=path):
                    self.assertEqual(self.client.get(path, headers=JSON).status_code, 200)
        finally:
            self.client.delete(f'/cohorts/{broken["id"]}')


if __name__ == '__main__':
    unittest.main()
