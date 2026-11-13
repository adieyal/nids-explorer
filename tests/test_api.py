"""Real-dataset JSON contracts for the Next.js frontend and legacy route parity."""
from dataclasses import asdict
from pathlib import Path
import tempfile
import unittest

from explorer.app import create_app
from explorer.data import Dataset, Filters, Module


JSON = {'Accept': 'application/json'}


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.app = create_app(Path(self.directory.name) / 'cohorts.sqlite')
        self.app.testing = True
        self.client = self.app.test_client()
        self.manifest = self.client.get('/metadata').get_json()
        self.metadata = self.client.get(self.manifest['url']).get_json()

    def test_overview_has_exact_query_results_and_shell_metadata(self) -> None:
        response = self.client.get('/?wave=2&age_min=20&age_max=30', headers=JSON)
        self.assertEqual(response.status_code, 200)
        payload = response.get_json()
        self.assertEqual(payload['page'], 'overview')
        with Dataset() as data:
            filters = Filters.parse({'wave': '2', 'age_min': '20', 'age_max': '30'})
            self.assertEqual(payload['data']['summary'], self.app.json.loads(self.app.json.dumps(data.summary(filters))))
            self.assertEqual(payload['data']['people'], [asdict(p) for p in data.people(filters)])
        self.assertEqual(self.client.get('/session').get_json()['saved_cohorts'], [])
        self.assertIsNone(payload['active_cohort_id'])
        self.assertEqual(payload['metadata_version'], self.manifest['version'])
        self.assertIn(Module.ROSTER, self.metadata['person_modules'])
        self.assertEqual(self.metadata['modules'][Module.ROSTER], 'Household roster')
        self.assertNotIn('meta', payload)
        self.assertNotIn('coverage', payload['data'])
        self.assertNotIn('outcome_labels', payload['data'])
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertIn('Accept', response.vary)
        self.assertTrue(self.client.get('/?wave=2').content_type.startswith('text/html'))

    def test_person_household_dictionary_and_cohort_pages_are_json(self) -> None:
        cases = (
            ('/people/720561?wave=2&domain=finances', 'person'),
            ('/households/2/218183?residents=0', 'household'),
            ('/variables?q=income&catalog_wave=2', 'variables'),
            ('/cohort?wave=2&age_min=20&age_max=20', 'cohort'),
            ('/saved-cohorts', 'saved_cohorts'),
        )
        for path, page in cases:
            with self.subTest(page=page):
                response = self.client.get(path, headers=JSON)
                self.assertEqual(response.status_code, 200)
                payload = response.get_json()
                self.assertEqual(payload['page'], page)
                self.assertIn('filters', payload['data'])
                if page == 'cohort':
                    self.assertNotIn('observations', payload['data']['history'])
                    self.assertEqual(len(payload['data']['history']['snapshots']), 4)
                    self.assertEqual(len(payload['data']['trajectory_data']['people']), payload['data']['history']['size'])
                    self.assertLessEqual(len(payload['data']['records']), 40)
                if page == 'person':
                    with Dataset() as data:
                        self.assertEqual(payload['data']['history'][1], asdict(data.history(720561)[1]))
                    self.assertEqual(payload['data']['navigation_context']['domain'], 'finances')

    def test_household_story_contains_every_wave_and_both_residency_views(self) -> None:
        response = self.client.get('/people/314585/households?wave=2&domain=education&from_household=407986&from_wave=4&from_residents=0', headers=JSON)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()['data']
        self.assertEqual([h['households'][0]['hhid'] for h in data['history']], [101012, 210000, 310179, 407986])
        self.assertEqual(len(data['snapshots']), 8)
        self.assertEqual({(s['wave'], s['residents']) for s in data['snapshots']}, {(w, r) for w in range(1, 5) for r in ('0', '1')})
        with Dataset() as dataset:
            from explorer.family import household_family
            for snapshot in data['snapshots']:
                expected = household_family(dataset, snapshot['wave'], snapshot['hhid'], snapshot['residents'] == '1')
                tables=data['family_tables']
                def reading_value(index: int):
                    reading=tables['readings'][index]
                    variable=self.metadata['variables'].get(reading['variable_id'])
                    field=f'{variable["module"]}.{variable["name"]}' if variable else reading['field']
                    return dict(person=reading['person'],field=field,raw=reading['value'],relationship=reading['relationship'])
                family=snapshot['family']
                links=[]
                for index in family['links']:
                    link=tables['links'][index]
                    links.append(dict(link,evidence=[reading_value(index) for index in link['evidence']]))
                hydrated=dict(nodes=[tables['nodes'][index] for index in family['nodes']],links=links,
                    readings=[reading_value(index) for index in family['readings']],notes=family['notes'])
                self.assertEqual(hydrated,self.app.json.loads(self.app.json.dumps(expected)))
                self.assertEqual({node['pid'] for node in data['layouts'][snapshot['layout']]['nodes']},{node.pid for node in expected.nodes})
                self.assertNotIn('family_diagram',snapshot)
        self.assertEqual(data['navigation_context']['from_household'], '407986')

    def test_story_preserves_ambiguity_gaps_and_explicit_selection_validation(self) -> None:
        ambiguous = self.client.get('/people/316891/households?wave=1', headers=JSON).get_json()['data']
        self.assertNotIn('chosen', ambiguous)
        self.assertNotIn('family', ambiguous)
        self.assertEqual(len(ambiguous['history'][0]['households']), 2)
        self.assertEqual(len(ambiguous['snapshots']), 16)
        selected = self.client.get('/people/316891/households?wave=1&hhid=106744', headers=JSON).get_json()['data']
        chosen=next(item for item in selected['history'][0]['households'] if item['hhid']==106744)
        self.assertFalse(chosen['resident'])
        gap = self.client.get('/people/600000/households?wave=1', headers=JSON).get_json()['data']
        self.assertNotIn('chosen', gap)
        self.assertEqual(gap['history'][0]['households'], [])
        self.assertEqual({s['wave'] for s in gap['snapshots']}, {4})
        for path, status in (
            ('/people/316891/households?wave=1&hhid=999', 400),
            ('/people/314585/households?residents=2', 400),
            ('/people/314585/households?domain=invalid', 400),
            ('/people/999999999/households', 404),
            ('/?wave=5', 400),
        ):
            with self.subTest(path=path):
                response = self.client.get(path, headers=JSON)
                self.assertEqual(response.status_code, status)
                self.assertEqual(response.get_json()['error']['status'], status)
                self.assertTrue(response.get_json()['error']['message'])
                self.assertEqual(response.headers['Cache-Control'], 'no-store')

    def test_saved_cohort_json_mutations_preserve_cookie_and_snapshot_members(self) -> None:
        response = self.client.post('/saved-cohorts', data={'name': 'API baseline', 'wave': '2', 'age_min': '20', 'age_max': '20'}, headers=JSON)
        self.assertEqual(response.status_code, 200)
        self.assertIn('/cohort?cohort_id=', response.get_json()['redirect'])
        self.assertIn('HttpOnly', response.headers['Set-Cookie'])
        page = self.client.get('/session').get_json()
        saved = page['active_cohort']
        self.assertEqual(saved['name'], 'API baseline')
        self.assertEqual(saved['baseline']['wave'], 2)
        overview = self.client.get('/?wave=2', headers=JSON).get_json()
        self.assertEqual(overview['data']['summary']['total'], saved['count'])
        cleared = self.client.post('/saved-cohorts/activate', data={'cohort_id': '', 'return_to': '/people/720561?wave=2'}, headers=JSON)
        self.assertEqual(cleared.get_json()['redirect'], '/people/720561?wave=2')
        self.assertIsNone(self.client.get('/session').get_json()['active_cohort'])
        activated = self.client.post('/saved-cohorts/activate', data={'cohort_id': saved['identifier'], 'return_to': '/'}, headers=JSON)
        self.assertEqual(activated.status_code, 200)
        self.assertEqual(self.client.get('/session').get_json()['active_cohort']['identifier'], saved['identifier'])
        for fields in ({'cohort_id': 'missing'}, {'cohort_id': '', 'return_to': '//external.example/'}):
            self.assertGreaterEqual(self.client.post('/saved-cohorts/activate', data=fields, headers=JSON).status_code, 400)

    def test_lookup_redirect_suggestions_and_csv_remain_available(self) -> None:
        lookup = self.client.get('/lookup?kind=person&identifier=720561&wave=2', headers=JSON)
        self.assertTrue(lookup.get_json()['redirect'].startswith('/people/720561?'))
        suggestions = self.client.get('/lookup/suggestions?kind=person&q=72056&wave=2', headers=JSON)
        self.assertEqual(suggestions.status_code, 200)
        self.assertTrue(any(item['identifier'] == 720561 for item in suggestions.get_json()))
        exported = self.client.get('/export.csv?wave=2&age_min=20&age_max=20', headers=JSON)
        self.assertEqual(exported.status_code, 200)
        self.assertIn('text/csv', exported.content_type)
        self.assertIn('pid', exported.data.decode())
