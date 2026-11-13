"""Legacy filter parameters as `f=` filters: translation, equivalence, drill-downs, errors and saved definitions."""

from __future__ import annotations

from contextlib import closing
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


def live(url: str) -> str:
    """The route that follows a cohort baseline today: the trajectories routes replaced `/cohort` and `/cohort.csv`."""
    parts = urlsplit(url)
    path = {'/cohort': '/trajectories', '/cohort.csv': '/trajectories.csv'}.get(parts.path, parts.path)
    return f'{path}?{parts.query}'


def comparable(body: object) -> object:
    """A response without the legacy filter echo, which names the parameters used."""
    if isinstance(body, dict) and isinstance(body.get('data'), dict):
        data = {key: value for key, value in body['data'].items() if key != 'filters'}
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
            url = live(url)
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
        for path in ('/', '/export.csv', '/trajectories', '/trajectories.csv'):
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
        response = self.client().post(
            '/cohorts', json={'name': 'Bad', 'kind': 'snapshot', 'wave': 4, 'filters': ['gender:robot']}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json()['error']['issues'], [{'concept': 'gender', 'message': "gender has no state 'robot'"}]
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
        cohort = self.client().get('/trajectories?wave=2&f=gender:female&f=age:20..30').get_json()
        self.assertEqual((cohort['filters'], cohort['warnings']), (['gender:female', 'age:20..30'], []))


class SavedCohortDefinitionTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store_path = Path(directory.name) / 'cohorts.sqlite'
        self.app = create_app(self.store_path)
        self.app.testing = True

    def legacy_row(self, identifier: str) -> str:
        """The definition kept in the renamed legacy table."""
        with closing(sqlite3.connect(self.store_path)) as connection:
            row = connection.execute('SELECT baseline FROM cohorts_v0 WHERE id=?', [identifier]).fetchone()
        return str(row[0])

    def test_saving_stores_a_snapshot_with_canonical_filters_and_the_view_wave(self) -> None:
        response = self.app.test_client().post(
            '/cohorts',
            json={'name': 'Women 20-30', 'kind': 'snapshot', 'wave': 2, 'filters': ['gender:female', 'age:20.0..30']},
        )
        self.assertEqual(response.status_code, 201)
        identifier = response.get_json()['id']
        saved = self.app.test_client().get(f'/cohorts/{identifier}').get_json()
        self.assertEqual((saved['kind'], saved['wave']), ('snapshot', 2))
        self.assertEqual(saved['origin']['filters'], ['gender:female', 'age:20..30'])
        expected = RULES.matching_people(RULES.parse_filters(saved['origin']['filters']), 2)
        self.assertEqual(saved['count'], len(expected))
        members = self.app.test_client().get(f'/members?cohort={identifier}&size=200').get_json()
        self.assertEqual([row[0] for row in members['rows']], list(expected[:200]))
        cohort = self.app.test_client().get(f'/trajectories?cohort={identifier}').get_json()
        self.assertEqual((cohort['filters'], cohort['warnings']), ([], []))
        self.assertEqual(cohort['size'], len(expected))

    def test_legacy_definitions_migrate_translated_and_are_never_rewritten(self) -> None:
        members = [314585, 760135]
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store_path = Path(directory.name) / 'cohorts.sqlite'
        capture.create_store(self.store_path, members)
        with closing(sqlite3.connect(self.store_path)) as connection:
            legacy = str(
                connection.execute('SELECT baseline FROM cohorts WHERE id=?', [capture.SAVED_ID]).fetchone()[0]
            )
        app = create_app(self.store_path)
        saved = app.test_client().get(f'/cohorts/{capture.SAVED_ID}').get_json()
        self.assertEqual((saved['kind'], saved['wave'], saved['count']), ('snapshot', 2, 2))
        self.assertEqual(saved['origin']['filters'], ['gender:female', 'age:20..30'])
        cohort = app.test_client().get(f'/trajectories?cohort={capture.SAVED_ID}').get_json()
        # Person 760135 has no wave-2 record: the trajectories follow only the members observed at the baseline.
        self.assertEqual(cohort['size'], 1)
        self.assertEqual(self.legacy_row(capture.SAVED_ID), legacy)


if __name__ == '__main__':
    unittest.main()
