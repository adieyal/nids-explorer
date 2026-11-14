"""`DuckDbValueCounts.state_people` and `GET /distribution/states` over the real survey, with source-read concepts
(docs/design/phase6.md §11.3). Event and relation concepts are in `test_events_integration.py`."""

from pathlib import Path
import tempfile
import unittest

from explorer.app import create_app
from explorer.composition import build_concepts, connect
from explorer.persistence.duckdb.distributions.counts import DuckDbValueCounts
from tests.user_concepts import temp_store_path

JSON = {'Accept': 'application/json'}
MARRIED = 'SELECT pid FROM individual_derived WHERE wave = 4 AND best_marstt = 1'
OBSERVED = 'SELECT pid FROM individual_derived WHERE wave = 4 AND best_marstt IN (1, 2, 3, 4, 5)'


class StatePeopleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection, temp_store_path())
        cls.counter = DuckDbValueCounts(cls.connection)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def pids(self, sql: str) -> frozenset[int]:
        return frozenset(int(row[0]) for row in self.connection.execute(sql).fetchall())

    def test_people_by_state_and_everyone_observed_match_sql(self) -> None:
        found = self.counter.state_people(self.concepts.plan('marital_status', 4))
        self.assertEqual(found.states['married'], self.pids(MARRIED))
        self.assertEqual(found.observed, self.pids(OBSERVED))
        self.assertEqual(frozenset().union(*found.states.values()), found.observed)
        self.assertEqual(
            set(found.states), {'married', 'living_with_partner', 'widowed', 'divorced_separated', 'never_married'}
        )


class StateCountsRouteTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.app = create_app(Path(self.directory.name) / 'cohorts.sqlite')
        self.app.testing = True
        self.client = self.app.test_client()
        self.connection = connect()
        self.addCleanup(self.connection.close)

    def count(self, sql: str) -> int:
        row = self.connection.execute(f'SELECT count(*) FROM ({sql})').fetchone()
        assert row is not None
        return int(row[0])

    def test_everyone_gets_the_payload_of_section_11_3(self) -> None:
        response = self.client.get('/distribution/states?c=marital_status&c=employment_status&state=married')
        self.assertEqual(response.status_code, 400)  # employment_status has no state married
        response = self.client.get('/distribution/states?c=marital_status&state=married')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        body = response.get_json()
        self.assertEqual(set(body), {'state', 'size', 'rows'})
        self.assertEqual(body['state'], 'married')
        self.assertEqual(body['size'], self.count('SELECT pid FROM persons'))
        (row,) = body['rows']
        self.assertEqual(row['concept'], 'marital_status')
        self.assertEqual([entry[0] for entry in row['waves']], [1, 2, 3, 4])
        wave, count, observed = row['waves'][3]
        self.assertEqual((wave, count, observed), (4, self.count(MARRIED), self.count(OBSERVED)))
        self.assertTrue(all(0 < entry[1] < entry[2] for entry in row['waves']))

    def test_filters_narrow_the_scope_as_members_does(self) -> None:
        query = 'wave=2&age_min=20&age_max=30'
        members = self.client.get(f'/members?{query}&size=0').get_json()
        everyone = self.client.get('/distribution/states?c=marital_status&state=married').get_json()
        narrowed = self.client.get(f'/distribution/states?c=marital_status&state=married&{query}').get_json()
        self.assertEqual(narrowed['size'], members['total'])
        self.assertLess(narrowed['size'], everyone['size'])
        for before, after in zip(everyone['rows'][0]['waves'], narrowed['rows'][0]['waves'], strict=True):
            self.assertLessEqual(after[1], before[1])
            self.assertLessEqual(after[2], before[2])
        self.assertLess(narrowed['rows'][0]['waves'][1][2], everyone['rows'][0]['waves'][1][2])

    def test_a_cohort_scopes_the_counts_to_its_members(self) -> None:
        created = self.client.post(
            '/cohorts', json={'name': 'Twenties', 'kind': 'dynamic', 'wave': 2, 'filters': ['age:20..30']}
        )
        self.assertEqual(created.status_code, 201)
        cohort = created.get_json()['id']
        scoped = self.client.get(f'/distribution/states?c=marital_status&state=married&cohort={cohort}').get_json()
        filtered = self.client.get('/distribution/states?c=marital_status&state=married&wave=2&f=age:20..30').get_json()
        self.assertEqual(scoped, filtered)

    def test_unknown_cohort_is_404_and_a_bad_request_is_400_with_the_concept_named(self) -> None:
        missing = self.client.get('/distribution/states?c=marital_status&state=married&cohort=nope')
        self.assertEqual((missing.status_code, missing.get_json()['error']['code']), (404, 'cohort_not_found'))
        cases = {
            "No concept is called 'nothing'": 'c=marital_status&c=nothing&state=married',
            'age is not a person category concept': 'c=age&state=married',
            "marital_status has no state 'yes'": 'c=marital_status&state=yes',
            "marital_status has no state ''": 'c=marital_status',
            'Choose from 1 to 16 concepts': 'state=yes',
        }
        for message, query in cases.items():
            with self.subTest(message):
                response = self.client.get(f'/distribution/states?{query}')
                error = response.get_json()['error']
                self.assertEqual((response.status_code, error['code']), (400, 'invalid_request'))
                self.assertIn(message, error['message'])


if __name__ == '__main__':
    unittest.main()
