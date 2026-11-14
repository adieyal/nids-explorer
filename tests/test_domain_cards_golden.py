"""Domain cards match, field for field, the golden output captured from the legacy implementation.

The fixture and its sample are made by `scripts/capture_domain_cards_golden.py`. The legacy output holds formatted
text ("R1,670.00"); the cards carry the numbers now, so the two compare as numbers. The person page no longer
shows cards, so they are built by the domains facade for the household the fixture recorded.
"""

from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict
import json
from pathlib import Path
import sys
import tempfile
import unittest

from explorer.app import create_app
from explorer.composition import build_concepts, build_distributions, build_domains, connect
from tests.user_concepts import temp_store_path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))

from capture_domain_cards_golden import saved_cohort

FIXTURE = Path(__file__).with_name('fixtures') / 'domain_cards_golden.json'
JSON = {'Accept': 'application/json'}
FIELDS = ('context_hhid', 'context_source')
# Family cards the legacy output never had: relation concepts (P6-7), counted by state key. No golden exists for them.
RELATION_KEYS = ('mother_coresidence', 'father_coresidence', 'partner_coresidence')
# Metadata the legacy output never had either: the three family cards above, and the life-events domain (P6-7).
ADDED_INDICATORS = ('family:2', 'family:3', 'family:4', *(f'life_events:{number}' for number in range(9)))
ADDED_DOMAIN = 'life_events'


def legacy_number(text: str) -> float:
    return float(text.replace('\N{MINUS SIGN}', '-').replace('R', '').replace(',', ''))


def same_number(text: str, value: object) -> bool:
    """Whether the legacy text ('' or 'Not recorded' for no number) is `value` to the cent."""
    if value is None:
        return text in ('', 'Not recorded')
    return isinstance(value, int | float) and abs(legacy_number(text) - value) < 0.005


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
        cls.connection = connect()
        concepts = build_concepts(cls.connection, temp_store_path())
        cls.domains = build_domains(concepts, build_distributions(cls.connection, concepts), store_path)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()
        cls.directory.cleanup()

    def test_fixture_covers_every_indicator_in_every_wave_for_at_least_40_people(self) -> None:
        cases = self.golden['cases']
        self.assertGreaterEqual(len({case['pid'] for case in cases}), 40)
        covered = {(case['wave'], card['indicator_id']) for case in cases for card in case['indicator_cards']}
        self.assertEqual(len(covered), 16 * 4)
        self.assertTrue(any(case['cohort'] for case in cases))
        self.assertTrue(any(case['context_hhid'] is None for case in cases))
        self.assertTrue(any(case['params'] for case in cases))

    def test_person_page_context_matches_the_legacy_output(self) -> None:
        def replay(case: dict) -> list[str]:
            params = {'wave': case['wave'], 'domain': case['domain'], **case['params']}
            if case['cohort']:
                params['cohort'] = self.cohort_id
            query = '&'.join(f'{key}={value}' for key, value in params.items())
            response = self.app.test_client().get(f'/people/{case["pid"]}?{query}', headers=JSON)
            label = f'{case["pid"]} {query.split("&cohort=")[0]}{" (saved cohort)" if case["cohort"] else ""}'
            if response.status_code != 200:
                return [f'{label} status {response.status_code}']
            data = response.get_json()['data']
            return [f'{label} {field}' for field in FIELDS if data[field] != case[field]]

        # Requests run concurrently only to keep the test short; each uses its own DuckDB cursor or connection.
        with ThreadPoolExecutor(8) as pool:
            mismatches = [item for found in pool.map(replay, self.golden['cases']) for item in found]
        self.assertEqual(mismatches, [], f'{len(mismatches)} of {len(self.golden["cases"])} cases differ')

    def test_cards_match_the_legacy_output(self) -> None:
        cohort = self.golden['cohort']
        mismatches = []
        for case in self.golden['cases']:
            cards = {
                key: self.domains.card(
                    key,
                    case['wave'],
                    pid=case['pid'],
                    hhid=case['context_hhid'],
                    persons=frozenset(cohort['members']) if case['cohort'] else None,
                    cohort_name=cohort['name'] if case['cohort'] else None,
                )
                for key in self.domains.get_domain(case['domain']).concepts
            }
            relations = [card for key, card in cards.items() if key in RELATION_KEYS]
            for card in relations:  # counted by state key: bars are labelled states, none is an unmapped value
                self.assertTrue(all(isinstance(bar.label, str) for bar in card.categories), card.concept)
            legacy = [card for key, card in cards.items() if key not in RELATION_KEYS]
            for expected, card in zip(case['indicator_cards'], legacy, strict=True):
                label = f'{case["pid"]} wave {case["wave"]} {expected["indicator_id"]} {card.concept}'
                numeric = asdict(card.numeric) if card.numeric else None
                source = card.source
                actual = {
                    'variable_id': f'{case["wave"]}:{source.module.value}:w{case["wave"]}_{source.column}'
                    if source
                    else None,
                    'available': card.available,
                    'population': card.population,
                    'raw': card.raw,
                    'total': card.total,
                    'excluded': card.excluded,
                    'numeric': numeric,
                    'categories': [asdict(bar) for bar in card.categories],
                    'same_percent': card.same_percent,
                    'explanation': card.explanation,
                }
                mismatches += [f'{label} {name}' for name, value in actual.items() if value != expected[name]]
                if isinstance(card.value, str):
                    if card.value != expected['value']:
                        mismatches.append(f'{label} value')
                elif not same_number(expected['value'], card.value):
                    mismatches.append(f'{label} value')
                if not same_number(expected['median_display'], numeric['median'] if numeric else None):
                    mismatches.append(f'{label} median')
        self.assertEqual(mismatches, [], f'{len(mismatches)} card fields differ')

    def test_indicator_and_domain_metadata_match(self) -> None:
        manifest = self.client.get('/metadata').get_json()
        metadata = self.client.get(manifest['url']).get_json()
        expected_domains = self.golden['metadata']['domains']
        self.assertEqual(set(metadata['domains']) - set(expected_domains), {ADDED_DOMAIN})
        for key, expected in expected_domains.items():
            actual = metadata['domains'][key]
            if key == 'family':  # the added cards follow the legacy ones
                self.assertEqual(actual['indicators'][: len(expected['indicators'])], expected['indicators'])
                self.assertEqual(
                    actual['indicators'][len(expected['indicators']) :], ['family:2', 'family:3', 'family:4']
                )
                actual = {**actual, 'indicators': expected['indicators']}
            self.assertEqual(actual, expected, key)
        indicators = self.golden['metadata']['indicators']
        self.assertEqual(sorted(metadata['indicators']), sorted([*indicators, *ADDED_INDICATORS]))
        for key, expected in indicators.items():
            with self.subTest(key):
                actual = metadata['indicators'][key]
                # Legacy listed marital status sources newest first; concepts list them in binding (wave) order.
                self.assertCountEqual(actual.pop('sources'), expected['sources'])
                self.assertEqual(actual, {name: value for name, value in expected.items() if name != 'sources'})


if __name__ == '__main__':
    unittest.main()
