"""The server runs several app processes over one user store (`python -m explorer --workers N`): a write in one must be
seen by the next request to any other, and the store's migration must not run twice at once."""

from concurrent.futures import ProcessPoolExecutor
from contextlib import closing
from multiprocessing import get_context
from pathlib import Path
import sqlite3
import tempfile
import unittest

from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from explorer.app import create_app
from explorer.composition import migrate_store, prepare_store
from explorer.modules.concepts import NewConcept
from explorer.modules.language import definition_to_document, parse_definition
from explorer.persistence.sqlite.cohort_schema import SCHEMA_VERSION
from explorer.persistence.sqlite.user_concepts import SqliteUserConceptStore
from tests.test_cohorts_routes import legacy_store

type Body = dict[str, object]


def body(response: TestResponse) -> Body:
    assert response.status_code < 300, response.get_json()
    payload = response.get_json()
    assert isinstance(payload, dict)
    return payload


def concept(key: str, text: str) -> NewConcept:
    return NewConcept(key, key, None, '', definition_to_document(parse_definition(text).definition))


class TwoAppsOneStoreTests(unittest.TestCase):
    """Two apps stand in for two workers; neither is told about the other's writes."""

    a: FlaskClient
    b: FlaskClient

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.store = Path(cls.directory.name) / 'cohorts.sqlite'
        cls.a = create_app(cls.store).test_client()
        cls.b = create_app(cls.store).test_client()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def answers(self, client: FlaskClient, cohort_id: str) -> tuple[int, int, int, int]:
        """Cohort size, members page total, trajectory size and chart total, each read twice so the second can come
        from the app's caches."""
        for _ in range(2):
            detail = body(client.get(f'/cohorts/{cohort_id}'))
            members = body(client.get(f'/members?cohort={cohort_id}&size=10'))
            trajectory = body(client.get(f'/trajectories?view=sankey&cohort={cohort_id}'))
            chart = body(client.get(f'/distribution?concept=gender&wave=2&cohort={cohort_id}'))
        counts = (detail['count'], members['total'], trajectory['size'], chart['total'])
        assert all(isinstance(count, int) for count in counts)
        return counts  # type: ignore[return-value]

    def test_a_cohort_edit_in_one_app_changes_the_other_apps_next_answers(self) -> None:
        created = body(
            self.a.post('/cohorts', json={'name': 'Women', 'kind': 'dynamic', 'wave': 2, 'filters': ['gender:female']})
        )
        women = self.answers(self.b, str(created['id']))
        self.assertEqual(len(set(women)), 1)
        edited = body(
            self.a.patch(f'/cohorts/{created["id"]}', json={'expected_version': 1, 'filters': ['gender:male']})
        )
        men = self.answers(self.b, str(created['id']))
        self.assertEqual(men, (edited['count'],) * 4)
        self.assertNotEqual(men, women)

    def test_a_user_concept_edit_in_one_app_changes_the_other_apps_cohort(self) -> None:
        writer = SqliteUserConceptStore(self.store)  # the other worker's adapter, writing to the shared file
        writer.add(concept('my.years', 'age'))
        created = body(
            self.b.post('/cohorts', json={'name': 'Young', 'kind': 'dynamic', 'wave': 2, 'filters': ['my.years:..24']})
        )
        young = self.answers(self.b, str(created['id']))
        self.assertGreater(young[0], 0)
        writer.replace('my.years', concept('my.years', 'age + 200'))
        self.assertEqual(self.answers(self.b, str(created['id'])), (0, 0, 0, 0))

    def test_domains_and_views_saved_in_one_app_are_listed_by_the_other(self) -> None:
        body(self.a.post('/domains', json={'name': 'Shared', 'concepts': ['age']}))
        domains = self.b.get('/domains').get_json()
        self.assertIn('Shared', [domain['name'] for domain in domains])
        view = {'name': 'Shared view', 'page': 'overview', 'params': [['wave', '2']]}
        body(self.a.post('/views', json=view))
        listed = body(self.b.get('/views?page=overview'))['views']
        self.assertIn('Shared view', [saved['name'] for saved in listed])  # type: ignore[union-attr]

    def test_cohorts_and_views_saved_in_one_app_are_found_by_the_others_search(self) -> None:
        def names(query: str) -> list[object]:
            found = body(self.b.get(f'/search?q={query}'))['groups']
            assert isinstance(found, list)
            return [item['name'] for group in found for item in group['items']]

        self.assertNotIn('Searchable cohort', names('searchable'))  # read once, so a cache would now be stale
        body(
            self.a.post(
                '/cohorts', json={'name': 'Searchable cohort', 'kind': 'dynamic', 'wave': 2, 'filters': ['gender:male']}
            )
        )
        body(self.a.post('/views', json={'name': 'Searchable view', 'page': 'overview', 'params': [['wave', '3']]}))
        self.assertEqual(names('searchable'), ['Searchable cohort', 'Searchable view'])

    def test_the_metadata_version_is_the_same_in_every_app(self) -> None:
        """Next may read the manifest from one worker and the versioned catalogue from another."""
        version = body(self.a.get('/metadata'))['version']
        self.assertEqual(body(self.b.get('/metadata'))['version'], version)
        self.assertEqual(self.b.get(f'/metadata/{version}').status_code, 200)


class MigrationTests(unittest.TestCase):
    def test_migrating_before_the_workers_start_leaves_them_nothing_to_migrate(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            store = Path(root) / 'cohorts.sqlite'
            legacy_store(store, 'a' * 32, 'Old', {'wave': '1', 'gender': '1'}, [760135, 314585])
            migrate_store(store)
            self.assertEqual(user_version(store), SCHEMA_VERSION)
            client = create_app(store).test_client()
            self.assertEqual(body(client.get(f'/cohorts/{"a" * 32}'))['count'], 2)

    def test_workers_starting_at_once_after_the_migration_all_start(self) -> None:
        """The server's order: one migration, then every worker builds its app at the same time. (Concurrent first
        migrations of a legacy store are not safe: their COMMITs can fail with `database is locked`.)"""
        with tempfile.TemporaryDirectory() as root:
            store = Path(root) / 'cohorts.sqlite'
            legacy_store(store, 'a' * 32, 'Old', {'wave': '1', 'gender': '1'}, [760135, 314585])
            migrate_store(store)
            context = get_context('spawn')
            processes = [context.Process(target=create_app, args=(store,)) for _ in range(4)]
            for process in processes:
                process.start()
            for process in processes:
                process.join()
            self.assertEqual([process.exitcode for process in processes], [0] * 4)
            self.assertEqual(user_version(store), SCHEMA_VERSION)
            with closing(sqlite3.connect(store)) as connection:
                self.assertEqual(connection.execute('SELECT count(*) FROM cohort').fetchone(), (1,))


def user_version(store: Path) -> int:
    with closing(sqlite3.connect(store)) as connection:
        version = connection.execute('PRAGMA user_version').fetchone()[0]
    assert isinstance(version, int)
    return version


if __name__ == '__main__':
    unittest.main()


class SeedTests(unittest.TestCase):
    def test_an_app_seeded_by_the_preparing_process_answers_as_an_unseeded_one(self) -> None:
        """The server reads the life events' relations in its spawned preparing process and seeds every worker with
        them; the seeds cross the process boundary keyed on the plan, and must answer exactly what a worker computes."""
        with tempfile.TemporaryDirectory() as root:
            store = Path(root) / 'cohorts.sqlite'
            with ProcessPoolExecutor(max_workers=1, mp_context=get_context('spawn')) as process:
                seeds = process.submit(prepare_store, store).result()
            self.assertEqual(len(seeds), 28)  # nine events, three or four waves each
            seeded = create_app(store, seeds=seeds).test_client()
            unseeded = create_app(store).test_client()
            states = '&'.join(f'c={key}' for key in ('event_birth', 'event_moved_household', 'event_school_exit'))
            for path in (
                '/people/301016/timeline?domain=life_events',
                '/people/301017/timeline?domain=life_events',
                f'/distribution/states?{states}&state=yes',
            ):
                with self.subTest(path=path):
                    self.assertEqual(body(seeded.get(path)), body(unseeded.get(path)))
