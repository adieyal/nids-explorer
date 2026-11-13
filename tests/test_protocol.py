"""Protocol compression must preserve the original source definitions and values."""
import gzip
import hashlib
from pathlib import Path
import tempfile
import unittest

from explorer.app import create_app
from explorer.cohorts import cohort_history, trajectories
from explorer.data import Dataset, Filters, Module

JSON = {'Accept': 'application/json'}


class ProtocolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.app = create_app(Path(self.directory.name) / 'cohorts.sqlite')
        self.app.testing = True
        self.client = self.app.test_client()
        self.manifest = self.client.get('/metadata').get_json()
        self.metadata_response = self.client.get(self.manifest['url'])
        self.metadata = self.metadata_response.get_json()

    def test_saved_list_revision_changes_across_clients_without_changing_active_scope(self) -> None:
        first=self.client.get('/saved-cohorts',headers=JSON).get_json()
        second=self.app.test_client()
        created=second.post('/saved-cohorts',data={'name':'Another tab', 'wave':'2', 'age_min':'130', 'age_max':'130'},headers=JSON)
        self.assertEqual(created.status_code,200)
        second.post('/saved-cohorts/activate',data={'cohort_id':'','return_to':'/'},headers=JSON)
        updated=self.client.get('/saved-cohorts',headers=JSON).get_json()
        self.assertIsNone(updated['active_cohort_id'])
        self.assertNotEqual(first['session_revision'],updated['session_revision'])
        session=self.client.get('/session').get_json()
        self.assertEqual(session['revision'],updated['session_revision'])
        self.assertEqual(session['saved_cohorts'][0]['name'],'Another tab')
        self.assertEqual(self.client.get('/saved-cohorts',headers=JSON).get_json()['session_revision'],updated['session_revision'])

    def test_all_metadata_definitions_roundtrip_with_qualified_ids(self) -> None:
        with Dataset() as data:
            total, variables = data.variables('', None, None, limit=100_000)
        self.assertEqual(len(self.metadata['variables']), total)
        self.assertEqual(total, 8180)
        for variable in variables:
            identifier = f'{variable.wave}:{variable.module}:{variable.source_name}'
            record = self.metadata['variables'][identifier]
            self.assertEqual(record['label'], variable.label)
            self.assertEqual(record['name'], variable.name)
            self.assertEqual(self.metadata['sources'][record['source_id']], variable.source)
            self.assertEqual(self.metadata['codebooks'][record['codebook_id']], variable.codes)
            self.assertNotIn('codes', record)
            self.assertNotIn('source', record)
        pid_definitions = [identifier for identifier, variable in self.metadata['variables'].items() if variable['source_name'] == 'pid']
        self.assertGreater(len(pid_definitions), 1)
        self.assertEqual(len(pid_definitions), len(set(pid_definitions)))
        content = {key: value for key, value in self.metadata.items() if key != 'version'}
        expected = hashlib.sha256(self.app.json.dumps(content, separators=(',', ':'), sort_keys=True).encode()).hexdigest()
        self.assertEqual(expected, self.manifest['version'])
        self.assertLess(len(self.metadata['sources']), total)
        self.assertLess(len(self.metadata['codebooks']), total)

    def test_metadata_cache_is_immutable_compressed_and_independent_of_session(self) -> None:
        response = self.metadata_response
        self.assertEqual(response.headers['Cache-Control'], 'public, max-age=31536000, immutable')
        self.assertIn('Accept-Encoding', response.vary)
        self.assertTrue(response.headers['ETag'].startswith('W/'))
        manifest = self.client.get('/metadata')
        self.assertEqual(manifest.headers['Cache-Control'], 'no-cache')
        compressed = self.client.get(self.manifest['url'], headers={'Accept-Encoding': 'gzip'})
        self.assertEqual(compressed.headers['Content-Encoding'], 'gzip')
        self.assertEqual(gzip.decompress(compressed.data), response.data)
        self.assertLess(len(compressed.data), len(response.data) / 3)
        conditional = self.client.get(self.manifest['url'], headers={'If-None-Match': response.headers['ETag'], 'Accept-Encoding': 'gzip'})
        self.assertEqual(conditional.status_code, 304)
        self.assertEqual(conditional.data, b'')
        identity = self.client.get(self.manifest['url'], headers={'Accept-Encoding': 'gzip;q=0, identity'})
        self.assertNotIn('Content-Encoding', identity.headers)
        self.assertEqual(identity.data, response.data)
        public = self.client.get(self.manifest['url'] + '?cohort_id=unknown', headers=JSON)
        self.assertEqual(public.status_code, 200)
        self.assertNotIn('Set-Cookie', public.headers)
        error = self.client.get('/metadata/unknown', headers=JSON)
        self.assertEqual(error.status_code, 404)
        self.assertEqual(error.headers['Cache-Control'], 'no-store')
        self.assertEqual(self.client.get('/session').headers['Cache-Control'], 'no-store')

    def test_source_fields_and_indicator_sources_are_values_and_catalog_references(self) -> None:
        response = self.client.get('/people/720561?wave=2&domain=finances', headers=JSON)
        payload = response.get_json()
        data = payload['data']
        self.assertEqual(set(payload), {'page', 'metadata_version', 'active_cohort_id', 'session_revision', 'data'})
        self.assertNotIn('current', data)
        self.assertNotIn('domains', data)
        self.assertNotIn('from_household', data)
        with Dataset() as dataset:
            exists, fields = dataset.fields(2, 720561, Module(data['selected_module']))
        self.assertEqual(data['module_exists'], exists)
        self.assertEqual(len(data['fields']), len(fields))
        for field, expected in zip(data['fields'], fields, strict=True):
            self.assertEqual(set(field), {'variable_id', 'value'})
            variable = self.metadata['variables'][field['variable_id']]
            codes = self.metadata['codebooks'][variable['codebook_id']]
            self.assertEqual(codes.get(field['value'], field['value']), expected.value)
            self.assertEqual(field['value'], expected.raw)
        for index, card in enumerate(data['indicator_cards']):
            self.assertEqual(card['indicator_id'], f'finances:{index}')
            self.assertIn(card['indicator_id'], self.metadata['indicators'])
            self.assertNotIn('indicator', card)
            self.assertNotIn('variable', card)
            if card['variable_id'] is not None:
                self.assertIn(card['variable_id'], self.metadata['variables'])

    def test_family_tables_deduplicate_evidence_and_preserve_absent_source_definitions(self) -> None:
        data = self.client.get('/people/720561/households?wave=2', headers=JSON).get_json()['data']
        self.assertEqual(set(data), {'filters', 'pid', 'history', 'snapshots', 'family_tables', 'layouts', 'navigation_context'})
        tables = data['family_tables']
        self.assertLessEqual(len(data['layouts']), len(data['snapshots']))
        self.assertLess(len(tables['nodes']), sum(len(snapshot['family']['nodes']) for snapshot in data['snapshots']))
        fallback = self.client.get('/people/304262/households?wave=1', headers=JSON).get_json()['data']['family_tables']
        missing = [reading for reading in fallback['readings'] if reading['variable_id'] is None]
        self.assertTrue(missing)
        self.assertTrue(all(reading['field'] == 'individual_derived.best_marstt' for reading in missing))
        for reading in tables['readings']:
            if reading['variable_id'] is not None:
                self.assertIn(reading['variable_id'], self.metadata['variables'])
                self.assertNotIn('field', reading)
            self.assertNotIn('raw', reading)
        for snapshot in data['snapshots']:
            self.assertNotIn('family_diagram', snapshot)
            self.assertLess(snapshot['layout'],len(data['layouts']))
            self.assertGreaterEqual(snapshot['layout'],0)
            family = snapshot['family']
            for index in family['nodes']:
                self.assertLess(index, len(tables['nodes']))
            for index in family['links']:
                self.assertLess(index, len(tables['links']))
                for evidence in tables['links'][index]['evidence']:
                    self.assertLess(evidence, len(tables['readings']))
            for index in family['readings']:
                self.assertLess(index, len(tables['readings']))

    def test_cohort_state_codes_preserve_every_actual_trajectory(self) -> None:
        data = self.client.get('/cohort?wave=2&age_min=20&age_max=20', headers=JSON).get_json()['data']
        self.assertNotIn('selected', data)
        self.assertNotIn('state_labels', data)
        self.assertEqual(set(data['trajectory_data']), {'waves', 'people'})
        with Dataset() as dataset:
            expected = trajectories(cohort_history(dataset, Filters.parse({'wave': '2', 'age_min': '20', 'age_max': '20'})))
        decoded = [(pid, [self.metadata['states'][state] for state in states]) for pid, states in data['trajectory_data']['people']]
        self.assertEqual(decoded, [(person.pid, list(person.states)) for person in expected.people])
        self.assertEqual(data['trajectory_data']['waves'], list(expected.waves))

    def test_dictionary_and_suggestions_reference_metadata_and_keep_legacy_shapes(self) -> None:
        data = self.client.get('/variables?q=income&catalog_wave=2', headers=JSON).get_json()['data']
        with Dataset() as dataset:
            total, expected = dataset.variables('income', 2, None)
        self.assertEqual(data['total'], total)
        self.assertEqual(data['records'], [f'{variable.wave}:{variable.module}:{variable.source_name}' for variable in expected])
        result = self.client.get('/search/suggestions?q=income&catalog_wave=2', headers=JSON).get_json()
        self.assertEqual(result['metadata_version'], self.manifest['version'])
        legacy = self.client.get('/search/suggestions?q=income&catalog_wave=2').get_json()
        restored = [dict(value=self.metadata['variables'][identifier]['source_name'], label=self.metadata['variables'][identifier]['label']) for identifier in result['variables']]
        self.assertEqual(restored, legacy)
        current_lookup = self.client.get('/lookup/suggestions?kind=person&q=72056&wave=2', headers=JSON).get_json()
        legacy_lookup = self.client.get('/lookup/suggestions?kind=person&q=72056&wave=2').get_json()
        self.assertTrue(current_lookup)
        for current, old in zip(current_lookup, legacy_lookup, strict=True):
            self.assertEqual(set(current), {'identifier', 'detail'})
            self.assertEqual(current, {key: old[key] for key in ('identifier', 'detail')})
