"""`POST /rules/check` (docs/design/phase5.md §8.1) over a temporary user store and the real survey file."""

from collections.abc import Mapping
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest import mock

from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from explorer.app import create_app
from explorer.composition import build_concepts, build_rules, connect
from explorer.modules.language import definition_to_document, parse_definition, parse_rule
from explorer.modules.rules import RulesFacade, RuleTimeout
from explorer.persistence.duckdb.rules.matching import DuckDbPeopleMatcher

RULE = 'marital_status in {married, living_with_partner} and age >= 30'
type Body = dict[str, object]


def body(response: TestResponse) -> Body:
    payload = response.get_json()
    assert isinstance(payload, dict)
    return payload


def as_dict(value: object) -> Mapping[str, object]:
    assert isinstance(value, dict)
    return value


def as_list(value: object) -> list[object]:
    assert isinstance(value, list)
    return value


class RuleCheckRouteTests(unittest.TestCase):
    client: FlaskClient
    store: Path
    directory: tempfile.TemporaryDirectory[str]
    rules: RulesFacade

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.store = Path(cls.directory.name) / 'cohorts.sqlite'
        cls.client = create_app(cls.store).test_client()
        survey = connect()
        cls.addClassCleanup(survey.close)
        cls.rules = build_rules(survey, build_concepts(survey, Path(cls.directory.name) / 'reference.sqlite'))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def tearDown(self) -> None:
        for cohort in as_list(body(self.client.get('/cohorts'))['cohorts']):
            self.client.delete(f'/cohorts/{as_dict(cohort)["id"]}')
        for concept in as_list(body(self.client.get('/concepts?provenance=user'))['concepts']):
            self.client.delete(f'/concepts/{as_dict(concept)["key"]}')

    def check(self, **fields: object) -> Body:
        response = self.client.post('/rules/check', json={'text': RULE, 'wave': 1, **fields})
        self.assertEqual(
            (response.status_code, response.headers['Cache-Control']), (200, 'no-store'), response.get_json()
        )
        return body(response)

    def refused(self, request: object) -> Mapping[str, object]:
        response = self.client.post('/rules/check', json=request)
        self.assertEqual(response.status_code, 400, response.get_json())
        error = as_dict(body(response)['error'])
        self.assertEqual((error['status'], error['code']), (400, 'invalid_request'))
        return error

    def test_a_rule_that_checks_is_counted_in_its_wave(self) -> None:
        found = self.check(cohort=None, count=True, sql=False)
        self.assertEqual(
            sorted(found),
            ['count', 'elapsed_ms', 'errors', 'filters', 'ok', 'population', 'readable', 'sql', 'warnings'],
        )
        predicate = parse_rule(RULE).predicate
        self.assertEqual((found['ok'], found['errors'], found['sql']), (True, [], None))
        self.assertEqual(found['count'], len(self.rules.matching_people(predicate, 1)))
        self.assertEqual(found['population'], len(self.rules.matching_people(None, 1)))
        self.assertIsInstance(found['elapsed_ms'], int)
        filters = as_list(found['filters'])
        self.assertTrue(filters and all(isinstance(text, str) for text in filters))
        self.assertIn('age', str(found['readable']))

    def test_the_sql_is_returned_on_request_without_counting(self) -> None:
        found = self.check(count=False, sql=True)
        self.assertEqual(
            (found['ok'], found['count'], found['population'], found['elapsed_ms']), (True, None, None, None)
        )
        self.assertIn('SELECT', str(found['sql']).upper())

    def test_count_defaults_to_true_and_sql_to_false(self) -> None:
        found = self.check()
        self.assertEqual((isinstance(found['count'], int), found['sql']), (True, None))

    def test_a_temporal_rule_gets_canonical_texts(self) -> None:
        text = (
            'exists waves a < b: marital_status@a in {married, living_with_partner}'
            ' and marital_status@b = divorced_separated'
        )
        found = self.check(text=text)
        self.assertEqual(found['ok'], True)
        self.assertEqual(
            found['filters'],
            ['exists waves a<b:marital_status:married,living_with_partner@a;marital_status:divorced_separated@b'],
        )

    def test_a_syntax_error_is_a_200_with_its_span(self) -> None:
        found = self.check(text='age >= and')
        self.assertEqual((found['ok'], found['filters'], found['readable']), (False, None, None))
        self.assertEqual(
            (found['count'], found['population'], found['sql'], found['elapsed_ms']), (None, None, None, None)
        )
        (error,) = as_list(found['errors'])
        diagnostic = as_dict(error)
        self.assertEqual(sorted(diagnostic), ['concept', 'end', 'message', 'start'])
        self.assertTrue(isinstance(diagnostic['start'], int) and isinstance(diagnostic['end'], int))
        self.assertTrue(0 <= int(str(diagnostic['start'])) <= int(str(diagnostic['end'])) <= len('age >= and'))

    def test_a_span_counts_code_points(self) -> None:
        text = 'age >= 1 and 🙂🙂 = x'
        (error,) = as_list(self.check(text=text)['errors'])
        diagnostic = as_dict(error)
        start, end = int(str(diagnostic['start'])), int(str(diagnostic['end']))
        self.assertEqual((start, text[start:end].startswith('🙂')), (13, True))
        self.assertLessEqual(end, len(text))

    def test_a_validation_error_names_the_concept_and_its_span(self) -> None:
        found = self.check(text='marital_status = married and mariatl_status = married')
        self.assertEqual((found['ok'], found['filters'], found['count']), (False, None, None))
        (error,) = as_list(found['errors'])
        diagnostic = as_dict(error)
        self.assertEqual(diagnostic['concept'], 'mariatl_status')
        self.assertIn('mariatl_status', str(diagnostic['message']))
        self.assertTrue(isinstance(diagnostic['start'], int) and isinstance(diagnostic['end'], int))

    def test_warnings_come_with_a_checked_rule(self) -> None:
        found = self.check(text='every wave w: marital_status@w = married')
        self.assertEqual(found['ok'], True)
        self.assertTrue(as_list(found['warnings']))
        self.assertEqual(sorted(as_dict(as_list(found['warnings'])[0])), ['concept', 'end', 'message', 'start'])

    def test_counting_that_times_out_is_an_error_beside_the_texts(self) -> None:
        with mock.patch.object(DuckDbPeopleMatcher, 'matching_people', side_effect=RuleTimeout(5)):
            found = self.check(text='age >= 31 and gender = male', sql=True)
        self.assertEqual((found['ok'], found['count']), (False, None))
        self.assertEqual(
            [as_dict(error)['message'] for error in as_list(found['errors'])],
            ['counting stopped after 5 s; simplify the rule or save it as a cohort'],
        )
        self.assertTrue(as_list(found['filters']) and found['readable'] and found['sql'])

    def test_an_over_long_rule_is_an_error_about_the_rule(self) -> None:
        found = self.check(text='x' * 4_001)
        self.assertEqual((found['ok'], found['filters']), (False, None))
        self.assertEqual(
            [as_dict(error)['message'] for error in as_list(found['errors'])], ['A rule has at most 4,000 characters.']
        )

    def test_a_cohort_scopes_the_count_and_the_population(self) -> None:
        cohort = self.client.post(
            '/cohorts', json={'name': 'Women', 'kind': 'dynamic', 'wave': 2, 'filters': ['gender:female']}
        )
        self.assertEqual(cohort.status_code, 201, cohort.get_json())
        detail = body(cohort)
        members = frozenset(self.rules.matching_people(parse_rule('gender = female').predicate, 2))
        wanted = members.intersection(self.rules.matching_people(parse_rule('age >= 30').predicate, 2))
        found = self.check(text='age >= 30', wave=2, cohort=detail['id'])
        self.assertEqual((found['population'], found['count']), (len(members), len(wanted)))
        self.assertEqual(found['population'], detail['count'])

    def test_the_cohorts_wave_is_the_default(self) -> None:
        cohort = body(
            self.client.post('/cohorts', json={'name': 'Wave 3', 'kind': 'dynamic', 'wave': 3, 'filters': []})
        )
        response = self.client.post('/rules/check', json={'text': 'age >= 30', 'cohort': cohort['id']})
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(body(response)['population'], cohort['count'])

    def test_an_unknown_cohort_is_404_and_an_invalid_one_409(self) -> None:
        missing = self.client.post('/rules/check', json={'text': RULE, 'wave': 1, 'cohort': 'nope'})
        self.assertEqual(missing.status_code, 404)
        self.assertEqual(as_dict(body(missing)['error'])['code'], 'cohort_not_found')
        created = body(
            self.client.post('/cohorts', json={'name': 'Broken', 'kind': 'dynamic', 'wave': 1, 'filters': ['age:30..']})
        )
        with closing(sqlite3.connect(self.store)) as connection:
            connection.execute(
                'UPDATE cohort_version SET predicate = ? WHERE cohort_id = ?',
                ['{"kind":"in","concept":"no_such_concept","states":["x"],"at":"view"}', created['id']],
            )
            connection.commit()
        broken = self.client.post('/rules/check', json={'text': RULE, 'wave': 1, 'cohort': created['id']})
        self.assertEqual(broken.status_code, 409)
        self.assertEqual(as_dict(body(broken)['error'])['code'], 'cohort_invalid')

    def test_a_malformed_body_is_a_400(self) -> None:
        self.assertIn('JSON', str(self.refused(None)['message']))
        self.assertIn('Unknown', str(self.refused({'text': RULE, 'wave': 1, 'extra': 1})['message']))
        self.assertIn('text', str(self.refused({'wave': 1})['message']))
        self.assertIn('wave', str(self.refused({'text': RULE})['message']))
        self.assertIn('wave', str(self.refused({'text': RULE, 'wave': '1'})['message']))
        self.assertIn('wave', str(self.refused({'text': RULE, 'wave': True})['message']))
        self.assertIn('5', str(self.refused({'text': RULE, 'wave': 5})['message']))
        self.assertIn('count', str(self.refused({'text': RULE, 'wave': 1, 'count': 'yes'})['message']))
        self.assertIn('sql', str(self.refused({'text': RULE, 'wave': 1, 'sql': 1})['message']))
        self.assertIn('cohort', str(self.refused({'text': RULE, 'wave': 1, 'cohort': 3})['message']))

    def test_a_rule_naming_an_invalid_user_concept_is_an_error_not_a_500(self) -> None:
        created = self.client.post(
            '/concepts',
            json={'key': 'my.broken', 'title': 'Broken', 'definition': 'age + 1', 'unit': None, 'note': ''},
        )
        self.assertEqual(created.status_code, 201, created.get_json())
        document = definition_to_document(parse_definition('no_such_concept + 1').definition)
        with closing(sqlite3.connect(self.store)) as connection:
            connection.execute('UPDATE user_concept SET definition = ? WHERE key = ?', [document, 'my.broken'])
            connection.execute('UPDATE user_concept_revision SET revision = revision + 1')
            connection.commit()
        for flags in ({}, {'sql': True}, {'count': False}):
            with self.subTest(flags=flags):
                found = self.check(text='my.broken > 3 and age >= 30', **flags)
                self.assertEqual(
                    (found['ok'], found['filters'], found['count'], found['sql']), (False, None, None, None)
                )
                (error,) = as_list(found['errors'])
                diagnostic = as_dict(error)
                self.assertEqual(diagnostic['concept'], 'my.broken')
                self.assertTrue(str(diagnostic['message']).startswith('my.broken is invalid: '))
                self.assertIn('no_such_concept', str(diagnostic['message']))
