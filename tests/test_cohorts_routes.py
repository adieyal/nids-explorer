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
            '/cohort',
            '/cohort.csv',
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
        self.assertEqual(scoped['active_cohort_id'], women['id'])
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
        for path in ('/', '/cohort', '/members', '/distribution?concept=gender', '/cohorts'):
            with self.subTest(path=path):
                joiner = '&' if '?' in path else '?'
                response = self.client.get(f'{path}{joiner}cohort={women["id"]}', headers=JSON)
                self.assertEqual(response.status_code, 200)
                self.assertNotIn('Set-Cookie', response.headers)


class LegacySessionTests(unittest.TestCase):
    """The saved-cohort cookie, `/session` and `/saved-cohorts`, backed by the cohorts store until P4-8."""

    def test_a_saved_snapshot_scopes_by_cookie_until_cohort_overrides_it(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            client = create_app(Path(root) / 'cohorts.sqlite').test_client()
            saved = client.post(
                '/saved-cohorts',
                data={'name': 'Unemployed under-25s', 'wave': '1', 'employment': 'unemployed', 'age_max': '24'},
            )
            self.assertEqual(saved.status_code, 200)
            identifier = str(body(saved)['redirect']).split('cohort_id=')[1]
            self.assertIn(f'nids_cohort={identifier}', saved.headers['Set-Cookie'])
            session = body(client.get('/session'))
            active = as_dict(session['active_cohort'])
            self.assertEqual((active['identifier'], active['name']), (identifier, 'Unemployed under-25s'))
            self.assertEqual(as_dict(active['baseline'])['wave'], 1)
            self.assertEqual(session['saved_cohorts'], [active])
            count = as_int(active['count'])
            self.assertGreater(count, 0)
            detail = body(client.get(f'/cohorts/{identifier}'))
            self.assertEqual(
                (detail['kind'], detail['count'], as_dict(detail['origin'])['filters']),
                ('snapshot', count, ['employment_status:unemployed_discouraged,unemployed_strict', 'age:..24']),
            )
            # The cookie scopes pages and keeps the cohort's own wave as the cohort baseline.
            page = body(client.get('/cohort?wave=4', headers=JSON))
            self.assertEqual(page['active_cohort_id'], identifier)
            self.assertEqual(as_dict(as_dict(page['data'])['history'])['size'], count)
            self.assertEqual(as_dict(page['data'])['conditions'], ['In cohort Unemployed under-25s'])
            export = list(csv.DictReader(io.StringIO(client.get('/cohort.csv?wave=4').data.decode('utf-8-sig'))))
            self.assertEqual(len(export), count * 4)
            self.assertEqual({row['baseline_wave'] for row in export}, {'1'})
            # The request's filters narrow the cohort at its wave.
            narrowed = body(client.get('/cohort?wave=4&f=age:..19', headers=JSON))
            self.assertLess(as_int(as_dict(as_dict(narrowed['data'])['history'])['size']), count)
            # `cohort=` wins over the cookie, and an empty value means the entire dataset.
            everyone = body(client.get('/cohort?wave=1&cohort=', headers=JSON))
            self.assertIsNone(everyone['active_cohort_id'])
            self.assertGreater(as_int(as_dict(as_dict(everyone['data'])['history'])['size']), count)
            # Saving inside an active cohort is refused, never done without it.
            inside = client.post('/saved-cohorts', data={'name': 'Inside', 'wave': '1'})
            self.assertEqual(inside.status_code, 400)
            duplicate = client.post('/saved-cohorts?cohort_id=', data={'name': 'unemployed UNDER-25s', 'wave': '1'})
            self.assertEqual(duplicate.status_code, 400)
            cleared = client.post('/saved-cohorts/activate', data={'cohort_id': '', 'return_to': '/'})
            self.assertEqual(body(cleared), {'redirect': '/'})
            self.assertIsNone(body(client.get('/session'))['active_cohort'])
            self.assertEqual(client.post('/saved-cohorts/activate', data={'cohort_id': 'gone'}).status_code, 404)
            self.assertEqual(
                client.post('/saved-cohorts/activate', data={'return_to': '//example.com'}).status_code, 400
            )
            self.assertEqual(client.get('/cohort?cohort_id=unknown').status_code, 404)
            self.assertEqual(client.get('/health').status_code, 200)

    def test_a_migrated_cohort_scopes_person_cards_by_cookie_and_by_cohort(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            store = Path(root) / 'cohorts.sqlite'
            legacy_store(store, 'b' * 32, 'Known family', {'wave': '4'}, [760135, 314585])
            client = create_app(store).test_client()
            for query in (f'cohort_id={"b" * 32}', f'cohort={"b" * 32}'):
                with self.subTest(query=query):
                    person = client.get(
                        f'/people/314585/timeline?wave=4&domain=finances&cell=household_income&{query}', headers=JSON
                    )
                    card = as_dict(as_dict(as_dict(body(person))['detail'])['card'])
                    self.assertEqual(as_dict(card['numeric'])['count'], 1)
                    self.assertEqual(as_dict(card['numeric'])['percentile'], 50)
                    self.assertIn('Known family', str(card['population']))
            rows = list(
                csv.DictReader(io.StringIO(client.get('/export.csv?wave=4').data.decode('utf-8-sig')))
            )  # the cookie scopes this
            self.assertEqual({int(row['pid']) for row in rows}, {314585, 760135})


class StartupMigrationTests(unittest.TestCase):
    def test_the_store_is_migrated_once_at_startup_and_restarts_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            store = Path(root) / 'cohorts.sqlite'
            legacy_store(store, 'a' * 32, 'Old', {'wave': '1', 'gender': '1'}, [760135, 314585])
            with mock.patch.object(composition, 'migrate', wraps=composition.migrate) as migrate:
                client = create_app(store).test_client()
                for path in ('/cohorts', '/session', f'/members?cohort={"a" * 32}', '/'):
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
