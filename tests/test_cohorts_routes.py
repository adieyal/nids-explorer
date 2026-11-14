"""The cohort JSON routes and the `cohort=` scope on data endpoints (docs/design/phase4.md §7.1–7.4), over a temporary
user store; and the legacy saved-cohort cookie, `/session` and routes, which the frontend reads until P4-8."""

from collections.abc import Mapping
from contextlib import closing
import csv
import io
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from explorer import composition
from explorer.app import create_app

JSON = {'Accept': 'application/json'}
MISSING_CONCEPT = '{"kind":"in","concept":"no_such_concept","states":["x"],"at":"view"}'
type Body = dict[str, object]


def body(response: TestResponse) -> Body:
    payload = response.get_json()
    assert isinstance(payload, dict)
    return payload


def legacy_store(path: Path, identifier: str, name: str, baseline: Mapping[str, str], members: list[int]) -> None:
    """A user store holding one saved cohort in the legacy `cohorts` table, which `create_app` migrates."""
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(
            'CREATE TABLE cohorts (id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, '
            'baseline TEXT NOT NULL, members TEXT NOT NULL, member_count INTEGER NOT NULL, created TEXT NOT NULL)'
        )
        connection.execute(
            'INSERT INTO cohorts VALUES (?, ?, ?, ?, ?, ?)',
            [identifier, name, json.dumps(baseline), json.dumps(members), len(members), '2026-01-01T00:00:00+00:00'],
        )
        connection.commit()


def as_dict(value: object) -> Mapping[str, object]:
    assert isinstance(value, dict)
    return value


def as_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


def as_int(value: object) -> int:
    assert isinstance(value, int)
    return value


class CohortRouteTests(unittest.TestCase):
    client: FlaskClient
    store: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.store = Path(cls.directory.name) / 'cohorts.sqlite'
        cls.client = create_app(cls.store).test_client()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def tearDown(self) -> None:
        for cohort in as_list(body(self.client.get('/cohorts'))['cohorts']):
            self.client.delete(f'/cohorts/{as_dict(cohort)["id"]}')

    def create(self, name: str, kind: str = 'dynamic', wave: int = 2, filters: tuple[str, ...] = ()) -> Body:
        response = self.client.post('/cohorts', json={'name': name, 'kind': kind, 'wave': wave, 'filters': filters})
        self.assertEqual(response.status_code, 201, response.get_json())
        return body(response)

    def error(self, response: TestResponse, status: int, code: str) -> Mapping[str, object]:
        self.assertEqual(response.status_code, status, response.get_json())
        found = as_dict(body(response)['error'])
        self.assertEqual((found['status'], found['code']), (status, code))
        return found

    def test_create_list_and_detail_shapes(self) -> None:
        women = self.create('Women', filters=('gender:female', 'age:20..30|age:60..'))
        self.assertEqual(
            sorted(women),
            [
                'count',
                'created',
                'filters',
                'id',
                'issues',
                'kind',
                'name',
                'origin',
                'status',
                'updated',
                'version',
                'warnings',
                'wave',
            ],
        )
        self.assertEqual(
            (women['kind'], women['version'], women['wave'], women['status'], women['origin']),
            ('dynamic', 1, 2, 'ok', None),
        )
        self.assertEqual(women['filters'], ['gender:female', 'age:20..30|age:60..'])
        self.assertGreater(as_int(women['count']), 0)
        everyone = self.create('Everyone in wave 3', wave=3)
        self.assertEqual(everyone['filters'], [])
        frozen = self.create('Frozen', kind='snapshot', filters=('gender:female', 'age:20..30|age:60..'))
        self.assertEqual((frozen['filters'], frozen['count']), (None, women['count']))
        self.assertEqual(
            frozen['origin'],
            {'kind': 'definition', 'wave': 2, 'filters': ['gender:female', 'age:20..30|age:60..'], 'source': None},
        )
        listed = self.client.get('/cohorts')
        self.assertEqual(listed.headers['Cache-Control'], 'no-store')
        summaries = as_list(body(listed)['cohorts'])
        self.assertEqual([as_dict(summary)['name'] for summary in summaries], ['Frozen', 'Everyone in wave 3', 'Women'])
        self.assertEqual(
            sorted(as_dict(summaries[2])), ['count', 'id', 'kind', 'name', 'status', 'updated', 'version', 'wave']
        )
        self.assertIsNone(as_dict(summaries[2])['count'])  # listing never evaluates a dynamic cohort
        self.assertEqual(body(self.client.get(f'/cohorts/{women["id"]}')), women)

    def test_bad_requests_are_400_with_issues(self) -> None:
        response = self.client.post(
            '/cohorts', json={'name': 'X', 'kind': 'dynamic', 'wave': 2, 'filters': ['gender:']}
        )
        found = self.error(response, 400, 'invalid_request')
        self.assertEqual(as_dict(as_list(found['issues'])[0])['concept'], 'gender')
        unknown = self.client.post(
            '/cohorts', json={'name': 'X', 'kind': 'dynamic', 'wave': 2, 'filters': ['no_such_concept:x']}
        )
        self.assertEqual(
            as_dict(as_list(self.error(unknown, 400, 'invalid_request')['issues'])[0])['concept'], 'no_such_concept'
        )
        for sent in (
            {'name': 'X', 'kind': 'dynamic', 'wave': 2},
            {'name': 'X', 'kind': 'household', 'wave': 2, 'filters': []},
            {'name': 'X', 'kind': 'dynamic', 'wave': 5, 'filters': []},
            {'name': 'X', 'kind': 'dynamic', 'wave': '2', 'filters': []},
            {'name': ' ', 'kind': 'dynamic', 'wave': 2, 'filters': []},
            {'name': 'X', 'kind': 'dynamic', 'wave': 2, 'filters': [], 'colour': 'red'},
        ):
            with self.subTest(sent=sent):
                self.error(self.client.post('/cohorts', json=sent), 400, 'invalid_request')
        self.error(self.client.post('/cohorts', data='not json'), 400, 'invalid_request')

    def test_names_conflict_and_unknown_cohorts_are_404(self) -> None:
        self.create('Women')
        self.error(
            self.client.post('/cohorts', json={'name': 'WOMEN', 'kind': 'dynamic', 'wave': 1, 'filters': []}),
            409,
            'name_taken',
        )
        for response in (
            self.client.get('/cohorts/nope'),
            self.client.patch('/cohorts/nope', json={'expected_version': 1, 'name': 'Y'}),
            self.client.delete('/cohorts/nope'),
            self.client.get('/cohorts/nope/versions'),
            self.client.post('/cohorts/nope/duplicate', json={'name': 'Y'}),
        ):
            self.assertEqual(self.error(response, 404, 'cohort_not_found')['cohort'], 'nope')

    def test_edits_rename_version_and_reject_stale_versions(self) -> None:
        cohort = self.create('Women', filters=('gender:female',))
        path = f'/cohorts/{cohort["id"]}'
        renamed = body(self.client.patch(path, json={'expected_version': 1, 'name': 'Girls'}))
        self.assertEqual((renamed['name'], renamed['version']), ('Girls', 1))
        moved = body(self.client.patch(path, json={'expected_version': 1, 'wave': 3}))
        self.assertEqual((moved['version'], moved['wave'], moved['filters']), (2, 3, ['gender:female']))
        edited = body(self.client.patch(path, json={'expected_version': 2, 'filters': ['gender:male']}))
        self.assertEqual((edited['version'], edited['wave'], edited['filters']), (3, 3, ['gender:male']))
        self.error(self.client.patch(path, json={'expected_version': 2, 'name': 'Late'}), 409, 'cohort_stale')
        self.error(self.client.patch(path, json={'name': 'No version'}), 400, 'invalid_request')
        versions = as_list(body(self.client.get(f'{path}/versions'))['versions'])
        self.assertEqual([as_dict(entry)['version'] for entry in versions], [3, 2, 1])
        self.assertEqual(
            sorted(as_dict(versions[0])), ['change', 'created', 'filters', 'from_version', 'version', 'wave']
        )
        self.assertEqual(
            [(as_dict(entry)['change'], as_dict(entry)['filters']) for entry in versions],
            [('edited', ['gender:male']), ('edited', ['gender:female']), ('created', ['gender:female'])],
        )
        restored = body(self.client.post(f'{path}/restore', json={'version': 1, 'expected_version': 3}))
        self.assertEqual((restored['version'], restored['wave'], restored['filters']), (4, 2, ['gender:female']))
        self.assertEqual(as_dict(as_list(body(self.client.get(f'{path}/versions'))['versions'])[0])['from_version'], 1)
        self.error(self.client.post(f'{path}/restore', json={'version': 1, 'expected_version': 3}), 409, 'cohort_stale')

    def test_a_snapshot_changes_only_its_wave(self) -> None:
        frozen = self.create('Frozen', kind='snapshot', filters=('gender:female',))
        path = f'/cohorts/{frozen["id"]}'
        self.error(self.client.patch(path, json={'expected_version': 1, 'filters': []}), 400, 'invalid_request')
        moved = body(self.client.patch(path, json={'expected_version': 1, 'wave': 4}))
        self.assertEqual((moved['wave'], moved['version'], moved['count']), (4, 2, frozen['count']))

    def test_duplicate_snapshot_combine_and_delete(self) -> None:
        women = self.create('Women', filters=('gender:female',))
        young = self.create('Young', filters=('age:15..24',))
        copy = self.client.post(f'/cohorts/{women["id"]}/duplicate', json={'name': 'Women again'})
        self.assertEqual(copy.status_code, 201)
        self.assertEqual((body(copy)['kind'], body(copy)['filters']), ('dynamic', ['gender:female']))
        frozen = self.client.post(f'/cohorts/{women["id"]}/snapshot', json={'name': 'Women frozen'})
        self.assertEqual(frozen.status_code, 201)
        self.assertEqual(
            as_dict(body(frozen)['origin'])['source'],
            {'id': women['id'], 'name': 'Women', 'version': 1, 'deleted': False},
        )
        both = self.client.post(
            '/cohorts/combine', json={'operation': 'intersection', 'a': women['id'], 'b': young['id'], 'name': 'Both'}
        )
        self.assertEqual(both.status_code, 201)
        both_count = as_int(body(both)['count'])
        filtered = body(self.client.get('/members?wave=2&f=gender:female&f=age:15..24&size=0'))
        self.assertEqual(both_count, filtered['total'])
        self.error(
            self.client.post(
                '/cohorts/combine', json={'operation': 'xor', 'a': women['id'], 'b': young['id'], 'name': 'Xor'}
            ),
            400,
            'invalid_request',
        )
        deleted = self.client.delete(f'/cohorts/{young["id"]}')
        self.assertEqual((deleted.status_code, deleted.data), (204, b''))
        operands = as_list(as_dict(body(self.client.get(f'/cohorts/{body(both)["id"]}'))['origin'])['operands'])
        self.assertEqual([as_dict(operand)['deleted'] for operand in operands], [False, True])
        self.assertEqual(as_dict(operands[1])['name'], 'Young')

    def invalidate(self, cohort_id: str) -> None:
        """Rewrites the cohort's current rule to name a concept that does not exist."""
        with closing(sqlite3.connect(self.store)) as connection:
            connection.execute(
                'UPDATE cohort_version SET predicate = ? WHERE cohort_id = ?', [MISSING_CONCEPT, cohort_id]
            )
            connection.commit()

    def test_an_invalid_cohort_is_listed_and_scoped_data_answers_409(self) -> None:
        broken = self.create('Broken', filters=('gender:female',))
        self.invalidate(str(broken['id']))
        detail = body(self.client.get(f'/cohorts/{broken["id"]}'))
        self.assertEqual((detail['status'], detail['count']), ('invalid', None))
        self.assertEqual(as_dict(as_list(detail['issues'])[0])['concept'], 'no_such_concept')
        self.assertEqual(as_dict(as_list(body(self.client.get('/cohorts'))['cohorts'])[0])['status'], 'invalid')
        self.error(self.client.post(f'/cohorts/{broken["id"]}/snapshot', json={'name': 'S'}), 409, 'cohort_invalid')
        for path in (
            '/',
            '/distribution?concept=gender',
            '/members',
            '/export.csv',
            '/people/314585',
            '/trajectories',
        ):
            with self.subTest(path=path):
                joiner = '&' if '?' in path else '?'
                found = self.error(
                    self.client.get(f'{path}{joiner}cohort={broken["id"]}', headers=JSON), 409, 'cohort_invalid'
                )
                self.assertEqual(
                    found['cohort'], {'id': broken['id'], 'name': 'Broken', 'kind': 'dynamic', 'version': 1}
                )
                self.assertEqual(as_dict(as_list(found['issues'])[0])['concept'], 'no_such_concept')
                missing = self.error(
                    self.client.get(f'{path}{joiner}cohort=gone', headers=JSON), 404, 'cohort_not_found'
                )
                self.assertEqual(missing['cohort'], 'gone')
        fixed = self.client.patch(f'/cohorts/{broken["id"]}', json={'expected_version': 1, 'filters': ['gender:male']})
        self.assertEqual(body(fixed)['status'], 'ok')

    def test_cohort_scope_narrows_data_endpoints_like_its_filters(self) -> None:
        women = self.create('Women', filters=('gender:female',))
        scoped = body(self.client.get(f'/?cohort={women["id"]}&wave=2', headers=JSON))
        filtered = body(self.client.get('/?wave=2&f=gender:female', headers=JSON))
        self.assertEqual(as_dict(as_dict(scoped['data'])['summary']), as_dict(as_dict(filtered['data'])['summary']))
        self.assertNotIn('active_cohort_id', scoped)
        narrowed = body(self.client.get(f'/?cohort={women["id"]}&wave=2&f=age:20..30', headers=JSON))
        both = body(self.client.get('/?wave=2&f=gender:female&f=age:20..30', headers=JSON))
        self.assertEqual(as_dict(narrowed['data'])['summary'], as_dict(both['data'])['summary'])
        chart = body(self.client.get(f'/distribution?concept=gender&wave=2&cohort={women["id"]}'))
        counts = {as_dict(bar)['key']: as_dict(bar)['count'] for bar in as_list(chart['bars'])}
        self.assertEqual(counts['female'], chart['total'])
        self.assertEqual(counts['female'], women['count'])
        self.assertEqual(set(counts), {'female'})  # bars without people are not sent
        trajectory = body(self.client.get(f'/trajectories?cohort={women["id"]}'))
        self.assertEqual((trajectory['size'], trajectory['baseline_wave']), (women['count'], 2))
        people = list(
            csv.DictReader(
                io.StringIO(self.client.get(f'/export.csv?wave=2&cohort={women["id"]}').data.decode('utf-8-sig'))
            )
        )
        self.assertEqual(len(people), women['count'])
        self.assertEqual({row['gender'] for row in people}, {'Female'})

    def test_a_cohort_edit_is_not_answered_from_a_cached_result(self) -> None:
        cohort = self.create('Women', filters=('gender:female',))
        path = f'/trajectories?view=sankey&cohort={cohort["id"]}'
        chart = f'/distribution?concept=gender&wave=2&cohort={cohort["id"]}'
        women, women_chart = body(self.client.get(path)), body(self.client.get(chart))
        self.assertEqual(women, body(self.client.get(path)))  # the second answers are the cached ones
        self.assertEqual(women_chart, body(self.client.get(chart)))
        self.assertEqual((women['size'], women_chart['total']), (cohort['count'], cohort['count']))
        edited = body(
            self.client.patch(f'/cohorts/{cohort["id"]}', json={'expected_version': 1, 'filters': ['gender:male']})
        )
        men, men_chart = body(self.client.get(path)), body(self.client.get(chart))
        self.assertEqual((men['size'], men_chart['total']), (edited['count'], edited['count']))
        self.assertNotEqual(men['size'], women['size'])
        self.assertEqual(men['flows'], body(self.client.get('/trajectories?view=sankey&wave=2&f=gender:male'))['flows'])
        self.assertEqual({as_dict(bar)['key'] for bar in as_list(men_chart['bars'])}, {'male'})

    def test_members_pages_are_compact_and_count_people_without_a_record(self) -> None:
        frozen = self.create('Wave 4 women', kind='snapshot', wave=4, filters=('gender:female',))
        first = self.client.get(f'/members?cohort={frozen["id"]}&size=50')
        self.assertLess(len(first.data), 12_000)  # 50 positional rows; the cohort page reloads ~600 KB today
        page = body(first)
        self.assertEqual(
            sorted(page), ['cohort', 'columns', 'page', 'pages', 'rows', 'size', 'total', 'wave', 'without_record']
        )
        self.assertEqual(
            page['columns'],
            [
                'pid',
                'age',
                'gender',
                'education',
                'employment',
                'hhid',
                'outcome',
                'household_size',
                'household_income',
            ],
        )
        self.assertEqual((page['wave'], page['total'], page['without_record']), (4, frozen['count'], 0))
        self.assertEqual(page['cohort'], {'id': frozen['id'], 'name': 'Wave 4 women', 'kind': 'snapshot', 'version': 1})
        rows = as_list(page['rows'])
        self.assertEqual(len(rows), 50)
        self.assertEqual({as_list(row)[2] for row in rows}, {'Female'})
        pids = [as_int(as_list(row)[0]) for row in rows]
        self.assertEqual(pids, sorted(pids))
        later = body(self.client.get(f'/members?cohort={frozen["id"]}&wave=1&size=200&page=2'))  # some joined later
        self.assertGreater(as_int(later['without_record']), 0)
        self.assertEqual(as_int(later['total']) + as_int(later['without_record']), frozen['count'])
        self.assertEqual((later['page'], later['size'], later['wave']), (2, 200, 1))
        self.assertEqual(later['pages'], -(-as_int(later['total']) // 200))
        counted = body(self.client.get(f'/members?cohort={frozen["id"]}&size=0&f=age:20..30'))
        self.assertEqual((counted['rows'], counted['pages'], counted['page']), ([], 0, 1))
        self.assertLess(as_int(counted['total']), as_int(frozen['count']))
        everyone = body(self.client.get('/members?wave=3&size=1&sort=age'))
        self.assertEqual((everyone['cohort'], everyone['without_record']), (None, 0))
        self.assertGreater(as_int(everyone['total']), 30_000)
        last = body(self.client.get(f'/members?cohort={frozen["id"]}&page=100000'))
        self.assertEqual(last['page'], last['pages'])
        for query in ('', 'wave=2&size=201', 'wave=2&size=-1', 'wave=2&page=0', 'wave=2&sort=name'):
            with self.subTest(query=query):
                self.assertEqual(self.client.get(f'/members?{query}').status_code, 400)

    def test_cohort_scope_sets_no_cookie(self) -> None:
        women = self.create('Women', filters=('gender:female',))
        for path in ('/', '/trajectories', '/members', '/distribution?concept=gender', '/cohorts'):
            with self.subTest(path=path):
                joiner = '&' if '?' in path else '?'
                response = self.client.get(f'{path}{joiner}cohort={women["id"]}', headers=JSON)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn('Set-Cookie', response.headers)


class UrlScopeTests(unittest.TestCase):
    """The active cohort is `cohort=` alone; the cookie, `cohort_id`, `/session` and `/saved-cohorts` are gone."""

    def test_a_snapshot_scopes_the_trajectories_and_their_export_by_url(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            client = create_app(Path(root) / 'cohorts.sqlite').test_client()
            filters = ['employment_status:unemployed_discouraged,unemployed_strict', 'age:..24']
            saved = client.post(
                '/cohorts', json={'name': 'Unemployed under-25s', 'kind': 'snapshot', 'wave': 1, 'filters': filters}
            )
            self.assertEqual(saved.status_code, 201)
            self.assertNotIn('Set-Cookie', saved.headers)
            detail = body(saved)
            identifier, count = str(detail['id']), as_int(detail['count'])
            self.assertGreater(count, 0)
            self.assertEqual(as_dict(detail['origin'])['filters'], filters)
            # The cohort scopes the trajectories and keeps its own wave as the baseline.
            page = body(client.get(f'/trajectories?wave=4&cohort={identifier}'))
            self.assertNotIn('active_cohort_id', page)
            self.assertEqual((page['size'], page['baseline_wave']), (count, 1))
            export = list(
                csv.DictReader(
                    io.StringIO(client.get(f'/trajectories.csv?wave=4&cohort={identifier}').data.decode('utf-8-sig'))
                )
            )
            self.assertEqual(len(export), count * 4)
            self.assertEqual({row['baseline_wave'] for row in export}, {'1'})
            # The request's filters narrow the cohort at its wave.
            narrowed = body(client.get(f'/trajectories?wave=4&cohort={identifier}&f=age:..19'))
            self.assertLess(as_int(narrowed['size']), count)
            # No cohort, or an empty one, is the entire dataset; a cookie or `cohort_id` names nothing.
            everyone = body(client.get('/trajectories?wave=1&cohort='))
            self.assertGreater(as_int(everyone['size']), count)
            client.set_cookie('nids_cohort', identifier)
            for query in ('wave=1', f'wave=1&cohort_id={identifier}'):
                with self.subTest(query=query):
                    page = body(client.get(f'/trajectories?{query}'))
                    self.assertEqual(page['size'], everyone['size'])
            unknown = client.get('/trajectories?cohort=unknown')
            self.assertEqual((unknown.status_code, as_dict(body(unknown)['error'])['code']), (404, 'cohort_not_found'))
            for method, path in (
                ('get', '/session'),
                ('get', '/saved-cohorts'),
                ('post', '/saved-cohorts'),
                ('post', '/saved-cohorts/activate'),
            ):
                with self.subTest(path=path, method=method):
                    self.assertIn(getattr(client, method)(path).status_code, (404, 405))
            self.assertEqual(client.get('/health').status_code, 200)

    def test_a_migrated_cohort_scopes_person_cards_and_the_export_by_url(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            store = Path(root) / 'cohorts.sqlite'
            legacy_store(store, 'b' * 32, 'Known family', {'wave': '4'}, [760135, 314585])
            client = create_app(store).test_client()
            person = client.get(
                f'/people/314585/timeline?wave=4&domain=finances&cell=household_income&cohort={"b" * 32}', headers=JSON
            )
            card = as_dict(as_dict(as_dict(body(person))['detail'])['card'])
            self.assertEqual(as_dict(card['numeric'])['count'], 1)
            self.assertEqual(as_dict(card['numeric'])['percentile'], 50)
            self.assertIn('Known family', str(card['population']))
            rows = list(
                csv.DictReader(
                    io.StringIO(client.get(f'/export.csv?wave=4&cohort={"b" * 32}').data.decode('utf-8-sig'))
                )
            )
            self.assertEqual({int(row['pid']) for row in rows}, {314585, 760135})


class StartupMigrationTests(unittest.TestCase):
    def test_the_store_is_migrated_once_at_startup_and_restarts_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            store = Path(root) / 'cohorts.sqlite'
            legacy_store(store, 'a' * 32, 'Old', {'wave': '1', 'gender': '1'}, [760135, 314585])
            with mock.patch.object(composition, 'migrate', wraps=composition.migrate) as migrate:
                client = create_app(store).test_client()
                for path in ('/cohorts', f'/members?cohort={"a" * 32}', '/'):
                    self.assertEqual(client.get(path, headers=JSON).status_code, 200)
                self.assertEqual(migrate.call_count, 1)
            with closing(sqlite3.connect(store)) as connection:
                self.assertEqual(connection.execute('PRAGMA user_version').fetchone(), (1,))
            restarted = create_app(store).test_client()
            old = body(restarted.get(f'/cohorts/{"a" * 32}'))
            self.assertEqual(
                (old['name'], old['kind'], old['count'], as_dict(old['origin'])['filters']),
                ('Old', 'snapshot', 2, ['gender:male']),
            )
            self.assertEqual(body(restarted.get(f'/members?cohort={"a" * 32}&wave=4'))['total'], 2)


if __name__ == '__main__':
    unittest.main()
