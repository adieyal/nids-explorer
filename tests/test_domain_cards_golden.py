"""Person-page domain cards match, field for field, the golden output captured from the legacy implementation.

The fixture and its sample are made by `scripts/capture_domain_cards_golden.py`.
"""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import tempfile
import unittest

from explorer.app import create_app

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from capture_domain_cards_golden import saved_cohort

FIXTURE = Path(__file__).with_name('fixtures') / 'domain_cards_golden.json'
JSON = {'Accept': 'application/json'}
FIELDS = ('context_hhid', 'context_source', 'indicator_cards')


class GoldenDomainCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.golden = json.loads(FIXTURE.read_text(encoding='utf-8'))
        cls.directory = tempfile.TemporaryDirectory()
        store_path = Path(cls.directory.name) / 'cohorts.sqlite'
        cohort = cls.golden['cohort']
        cls.cohort_id = saved_cohort(store_path, cohort['name'], cohort['members'])
        cls.app = create_app(store_path)
        cls.client = cls.app.test_client()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def test_fixture_covers_every_indicator_in_every_wave_for_at_least_40_people(self) -> None:
        cases = self.golden['cases']
        self.assertGreaterEqual(len({case['pid'] for case in cases}), 40)
        covered = {(case['wave'], card['indicator_id']) for case in cases for card in case['indicator_cards']}
        self.assertEqual(len(covered), 16 * 4)
        self.assertTrue(any(case['cohort'] for case in cases))
        self.assertTrue(any(case['context_hhid'] is None for case in cases))
        self.assertTrue(any(case['params'] for case in cases))

    def test_cards_match_the_legacy_output(self) -> None:
        def replay(case: dict) -> list[str]:
            params = {'wave': case['wave'], 'domain': case['domain'], **case['params']}
            if case['cohort']:
                params['cohort_id'] = self.cohort_id
            query = '&'.join(f'{key}={value}' for key, value in params.items())
            response = self.app.test_client().get(f'/people/{case["pid"]}?{query}', headers=JSON)
            label = f'{case["pid"]} {query.split("&cohort_id")[0]}{" (saved cohort)" if case["cohort"] else ""}'
            if response.status_code != 200:
                return [f'{label} status {response.status_code}']
            data = response.get_json()['data']
            return [f'{label} {field}' for field in FIELDS if data[field] != case[field]]

        # Requests run concurrently only to keep the test short; each uses its own DuckDB cursor or connection.
        with ThreadPoolExecutor(8) as pool:
            mismatches = [item for found in pool.map(replay, self.golden['cases']) for item in found]
        self.assertEqual(mismatches, [], f'{len(mismatches)} of {len(self.golden["cases"])} cases differ')

    def test_indicator_and_domain_metadata_match(self) -> None:
        manifest = self.client.get('/metadata').get_json()
        metadata = self.client.get(manifest['url']).get_json()
        self.assertEqual(metadata['domains'], self.golden['metadata']['domains'])
        indicators = self.golden['metadata']['indicators']
        self.assertEqual(sorted(metadata['indicators']), sorted(indicators))
        for key, expected in indicators.items():
            with self.subTest(key):
                actual = metadata['indicators'][key]
                # Legacy listed marital status sources newest first; concepts list them in binding (wave) order.
                self.assertCountEqual(actual.pop('sources'), expected['sources'])
                self.assertEqual(actual, {name: value for name, value in expected.items() if name != 'sources'})


if __name__ == '__main__':
    unittest.main()
