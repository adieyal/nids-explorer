"""Legacy filter parameters as `f=` filters: translation, equivalence, drill-downs, errors and saved definitions."""

from __future__ import annotations

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from urllib.parse import parse_qsl, urlencode, urlsplit

from flask import Flask
from flask.testing import FlaskClient

from explorer.app import create_app
from explorer.data import Employment, Filters, Gender, Outcome
from explorer.saved import CohortStore
from tests.legacy_selection import RULES

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import capture_legacy_filter_goldens as capture  # noqa: E402

JSON = {'Accept': 'application/json'}
FILTER_PARAMETERS = {'wave', 'gender', 'employment', 'outcome'} | {
    f'{name}_{end}' for name in ('age', 'size', 'income') for end in ('min', 'max')
}


def translated(url: str) -> str:
    """The same request with its legacy filter parameters replaced by their `f=` filters."""
    parts = urlsplit(url)
    pairs = parse_qsl(parts.query)
    filters = Filters.parse(dict(pairs))
    kept = [(key, value) for key, value in pairs if key not in FILTER_PARAMETERS]
    query = [('wave', str(filters.wave)), *(('f', text) for text in filters.predicate_filters()), *kept]
    return f'{parts.path}?{urlencode(query)}'


def counted(summary: dict[str, list[dict[str, object]]]) -> object:
    """A summary without its drill-downs, which name the filters that reached it."""
    return {
        **summary,
        'charts': [
            {**chart, 'bars': [{'label': bar['label'], 'count': bar['count']} for bar in chart['bars']]}
            for chart in summary['charts']
        ],
    }


def comparable(body: object) -> object:
    """A response without the legacy filter echo and the cohort's wording of it, which name the parameters used."""
    if isinstance(body, dict) and isinstance(body.get('data'), dict):
        data = {key: value for key, value in body['data'].items() if key not in ('filters', 'conditions')}
        return {**body, 'data': data}
    return body


class LegacyFilterTranslationTests(unittest.TestCase):
    def test_each_legacy_parameter_has_its_f_filter(self) -> None:
        cases = {
            Filters(gender=Gender.MALE): ('gender:male',),
            Filters(gender=Gender.FEMALE): ('gender:female',),
            Filters(gender=Gender.UNKNOWN): ('gender:missing',),
            Filters(employment=Employment.INACTIVE): ('employment_status:not_economically_active',),
            Filters(employment=Employment.DISCOURAGED): ('employment_status:unemployed_discouraged',),
            Filters(employment=Employment.UNEMPLOYED): ('employment_status:unemployed_strict',),
            Filters(employment=Employment.ALL_UNEMPLOYED): (
                'employment_status:unemployed_discouraged,unemployed_strict',
            ),
            Filters(employment=Employment.EMPLOYED): ('employment_status:employed',),
            Filters(employment=Employment.UNKNOWN): ('employment_status:missing',),
            Filters(outcome=Outcome.SUCCESS): ('interview_outcome:interviewed',),
            Filters(outcome=Outcome.NOT_CORESIDENT): ('interview_outcome:not_co_resident',),
            Filters(outcome=Outcome.MISSING): ('interview_outcome:missing',),
            Filters(age_min=20): ('age:20..',),
            Filters(age_max=30): ('age:..30',),
            Filters(age_min=20, age_max=30): ('age:20..30',),
            Filters(size_min=3, size_max=4): ('household_residents:3..4',),
            Filters(income_max=2000): ('household_income:..<2000',),
            Filters(income_min=2000, income_max=5000): ('household_income:2000..<5000',),
            Filters(income_min=0): ('household_income:0..',),
            Filters(wave=2): (),
            Filters(gender=Gender.FEMALE, outcome=Outcome.MISSING, age_min=1, size_max=9, income_min=5): (
                'gender:female',
                'interview_outcome:missing',
                'age:1..',
                'household_residents:..9',
                'household_income:5..',
            ),
        }
        for filters, expected in cases.items():
            with self.subTest(filters=filters):
                self.assertEqual(filters.predicate_filters(), expected)

    def test_every_translation_is_canonical_and_valid_in_every_wave(self) -> None:
        for wave in range(1, 5):
            options = [
                *(Filters(wave=wave, gender=gender) for gender in Gender),
                *(Filters(wave=wave, employment=employment) for employment in Employment),
                *(Filters(wave=wave, outcome=outcome) for outcome in Outcome),
                Filters(wave=wave, age_min=0, age_max=130, size_min=0, size_max=1000, income_min=0, income_max=10),
            ]
            for filters in options:
                texts = filters.predicate_filters()
                if not texts:
                    continue
                with self.subTest(filters=filters):
                    predicate = RULES.parse_filters(texts)
                    assert predicate is not None
                    self.assertEqual(RULES.format_filters(predicate), texts)
                    self.assertEqual(RULES.validate(predicate), type(RULES.validate(predicate))((), ()))


class LegacyAndFilterUrlTests(unittest.TestCase):
    app: Flask

    @classmethod
    def setUpClass(cls) -> None:
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.store = Path(directory.name) / 'cohorts.sqlite'
        cls.app = create_app(cls.store)
        cls.app.testing = True

    def client(self) -> FlaskClient:
        return self.app.test_client()

    def test_legacy_urls_and_their_f_urls_return_identical_results(self) -> None:
        checked = 0
        for url in capture.URLS:
            path = urlsplit(url).path
            if path not in ('/', '/export.csv', '/cohort', '/cohort.csv') or 'cohort_id' in url:
                continue
            legacy = self.client().get(url, headers=JSON)
            if legacy.status_code != 200:
                continue
            with self.subTest(url=url):
                current = self.client().get(translated(url), headers=JSON)
                self.assertEqual(current.status_code, 200)
                if legacy.mimetype == 'text/csv':
                    self.assertEqual(current.get_data(as_text=True), legacy.get_data(as_text=True))
                else:
                    self.assertEqual(comparable(current.get_json()), comparable(legacy.get_json()))
                checked += 1
        self.assertGreaterEqual(checked, 50)

    def test_mixed_legacy_and_f_parameters_are_anded(self) -> None:
        mixed = self.client().get('/?wave=2&gender=2&f=age:20..30', headers=JSON).get_json()['data']
        only = self.client().get('/?wave=2&f=gender:female&f=age:20..30', headers=JSON).get_json()['data']
        self.assertEqual(mixed['predicate'], {'filters': ['gender:female', 'age:20..30'], 'warnings': []})
        self.assertEqual(mixed['summary'], only['summary'])
        self.assertEqual(mixed['people'], only['people'])

    def test_drill_downs_are_f_filters_selecting_the_counted_people(self) -> None:
        for url in ('/?wave=2&age_min=20&age_max=30', '/?wave=3&gender=1&employment=unemployed&outcome=1'):
            data = self.client().get(url, headers=JSON).get_json()['data']
            current = data['predicate']['filters']
            for chart in data['summary']['charts']:
                metric = 'total' if chart['unit'] == 'people' else 'households'
                for bar in chart['bars']:
                    if not bar['count']:
                        continue
                    with self.subTest(url=url, chart=chart['title'], bar=bar['label']):
                        self.assertIsNone(bar['changes'])
                        self.assertEqual(bar['filters'][: len(current)], current)
                        target = urlencode([('wave', data['filters']['wave']), *(('f', f) for f in bar['filters'])])
                        narrowed = self.client().get(f'/?{target}', headers=JSON).get_json()['data']
                        self.assertEqual(narrowed['summary'][metric], bar['count'])
        bars = {
            bar['label']: bar['filters'][-1]
            for chart in self.client().get('/?wave=4', headers=JSON).get_json()['data']['summary']['charts']
            for bar in chart['bars']
        }
        dash = '\N{EN DASH}'
        self.assertEqual(bars[f'15{dash}24'], 'age:15..<25')
        self.assertEqual(bars['65+'], 'age:65..')
        self.assertEqual(bars[f'3{dash}4'], 'household_residents:3..<5')
        self.assertEqual(bars['7+'], 'household_residents:7..')
        self.assertEqual(bars[f'R2,000{dash}<5,000'], 'household_income:2000..<5000')
        self.assertEqual(bars['Female'], 'gender:female')

    def test_drill_downs_select_what_the_legacy_drill_downs_selected(self) -> None:
        golden = json.loads((ROOT / 'tests/fixtures/legacy_filter_goldens.json').read_text())
        for url in ('/?wave=2&age_min=20&age_max=30', '/?wave=1&income_min=2000&income_max=5000'):
            filters = Filters.parse(dict(parse_qsl(urlsplit(url).query)))
            old = golden['responses'][url]['body']['data']['summary']['charts']
            new = self.client().get(url, headers=JSON).get_json()['data']['summary']['charts']
            for old_chart, new_chart in zip(old, new, strict=True):
                for old_bar, new_bar in zip(old_chart['bars'], new_chart['bars'], strict=True):
                    with self.subTest(url=url, bar=old_bar['label']):
                        legacy = self.client().get('/?' + urlencode(filters.query(**old_bar['changes'])), headers=JSON)
                        target = urlencode([('wave', filters.wave), *(('f', text) for text in new_bar['filters'])])
                        current = self.client().get(f'/?{target}', headers=JSON).get_json()['data']
                        if legacy.status_code == 400:
                            # A legacy drill-down from a zero-count bar outside the current range had its minimum
                            # above its maximum; the f= drill-down selects nobody instead.
                            self.assertEqual(old_bar['count'], 0)
                            self.assertEqual(current['summary']['total'], 0)
                            continue
                        self.assertEqual(counted(current['summary']), counted(legacy.get_json()['data']['summary']))
                        self.assertEqual(current['people'], legacy.get_json()['data']['people'])

    def test_unknown_or_malformed_filters_are_400_with_issues(self) -> None:
        cases = {
            'f=gender': (None, "expected '<concept>:<condition>'"),
            'f=Gender:male': ('Gender', 'is not a concept key'),
            'f=age:5..x': ('age', "'x' is not a number"),
            'f=nope:x': ('nope', "no concept is called 'nope'"),
            'f=gender:robot': ('gender', "gender has no state 'robot'"),
            'f=age:30..20': ('age', 'age range minimum 30 is above maximum 20'),
            'f=age:1..@7': ('age', 'wave 7 does not exist'),
            'f=age:male': ('age', 'age is not a category concept'),
            'f=gender:missing(lost)': ('gender', "'lost' is not a missing reason"),
        }
        for path in ('/', '/export.csv', '/cohort', '/cohort.csv'):
            for query, (concept, message) in cases.items():
                with self.subTest(path=path, query=query):
                    response = self.client().get(f'{path}?{query}', headers=JSON)
                    self.assertEqual(response.status_code, 400)
                    body = response.get_json()
                    self.assertEqual(body['error']['status'], 400)
                    self.assertIn(message, body['error']['message'])
                    self.assertEqual(len(body['issues']), 1)
                    self.assertEqual(body['issues'][0]['concept'], concept)
                    self.assertIn(message, body['issues'][0]['message'])
        response = self.client().post('/saved-cohorts', data={'name': 'Bad', 'f': 'gender:robot'})
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json()['issues'], [{'concept': 'gender', 'message': "gender has no state 'robot'"}]
        )

    def test_warnings_are_returned_with_the_results(self) -> None:
        data = self.client().get('/?wave=4&f=net_worth:0..@2', headers=JSON).get_json()['data']
        self.assertEqual(data['summary']['total'], 0)
        self.assertEqual(
            data['predicate'],
            {
                'filters': ['net_worth:0..@2'],
                'warnings': [
                    {
                        'concept': 'net_worth',
                        'message': 'net_worth is not collected in wave 2, so every value there is missing',
                    }
                ],
            },
        )
        cohort = self.client().get('/cohort?wave=2&f=gender:female&f=age:20..30', headers=JSON).get_json()['data']
        self.assertEqual(cohort['predicate'], {'filters': ['gender:female', 'age:20..30'], 'warnings': []})
        self.assertEqual(cohort['conditions'], ['gender:female', 'age:20..30'])


class SavedCohortDefinitionTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store_path = Path(directory.name) / 'cohorts.sqlite'
        self.app = create_app(self.store_path)
        self.app.testing = True

    def stored(self, identifier: str) -> str:
        with closing(sqlite3.connect(self.store_path)) as connection:
            row = connection.execute('SELECT baseline FROM cohorts WHERE id=?', [identifier]).fetchone()
        return str(row[0])

    def test_saving_stores_canonical_filters_and_the_view_wave(self) -> None:
        response = self.app.test_client().post(
            '/saved-cohorts', data={'name': 'Women 20-30', 'wave': '2', 'gender': '2', 'f': 'age:20.0..30'}
        )
        self.assertEqual(response.status_code, 200)
        identifier = response.get_json()['redirect'].split('cohort_id=')[1]
        self.assertEqual(json.loads(self.stored(identifier)), {'wave': 2, 'filters': ['gender:female', 'age:20..30']})
        saved = CohortStore(self.store_path).get(identifier)
        assert saved is not None
        self.assertEqual(saved.filters, ('gender:female', 'age:20..30'))
        self.assertEqual(saved.summary.baseline, Filters(wave=2))
        expected = RULES.matching_people(RULES.parse_filters(saved.filters), 2)
        self.assertEqual(saved.members, expected)
        cohort = self.app.test_client().get(f'/cohort?cohort_id={identifier}', headers=JSON).get_json()['data']
        self.assertEqual(cohort['predicate'], {'filters': ['gender:female', 'age:20..30'], 'warnings': []})
        self.assertEqual(cohort['conditions'], ['gender:female', 'age:20..30'])
        self.assertEqual(cohort['history']['size'], len(expected))

    def test_legacy_definitions_load_translated_and_are_never_rewritten(self) -> None:
        members = [314585, 760135]
        capture.create_store(self.store_path, members)
        legacy = self.stored(capture.SAVED_ID)
        saved = CohortStore(self.store_path).get(capture.SAVED_ID)
        assert saved is not None
        self.assertEqual(saved.summary.baseline, capture.SAVED_BASELINE)
        self.assertEqual(saved.filters, ('gender:female', 'age:20..30'))
        self.assertEqual(saved.members, tuple(members))
        cohort = self.app.test_client().get(f'/cohort?cohort_id={capture.SAVED_ID}', headers=JSON).get_json()['data']
        self.assertEqual(cohort['predicate'], {'filters': ['gender:female', 'age:20..30'], 'warnings': []})
        self.assertEqual(cohort['conditions'], ['Female', 'Age ≥ 20', 'Age ≤ 30'])
        self.assertEqual(self.app.test_client().get('/session').status_code, 200)
        self.assertEqual(self.stored(capture.SAVED_ID), legacy)


if __name__ == '__main__':
    unittest.main()
