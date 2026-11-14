"""The concept routes of phase 5 (docs/design/phase5.md §8.2) over a temporary user store and the real survey file:
checking a definition, creating, listing, changing and deleting user concepts, the detail's new fields, and the moved
read routes."""

from collections.abc import Mapping
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from flask.testing import FlaskClient
from werkzeug.test import TestResponse

from explorer.app import create_app
from explorer.modules.language import definition_to_document, parse_definition

INCOME = 'household_income / household_residents'
TEEN = 'age in 13..19 and employment_status = employed'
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


class ConceptRouteTests(unittest.TestCase):
    client: FlaskClient
    store: Path
    directory: tempfile.TemporaryDirectory[str]

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.store = Path(cls.directory.name) / 'cohorts.sqlite'
        cls.client = create_app(cls.store).test_client()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def tearDown(self) -> None:
        with closing(sqlite3.connect(self.store)) as connection:
            connection.execute('DELETE FROM user_concept')
            connection.execute('UPDATE user_concept_revision SET revision = revision + 1')
            connection.commit()

    def create(
        self, key: str, definition: str, title: str = 'A concept', unit: str | None = None, note: str = ''
    ) -> TestResponse:
        return self.client.post(
            '/concepts', json={'key': key, 'title': title, 'definition': definition, 'unit': unit, 'note': note}
        )

    def made(self, key: str, definition: str, **fields: str | None) -> Body:
        response = self.create(key, definition, **fields)  # type: ignore[arg-type]
        self.assertEqual(response.status_code, 201, response.get_json())
        return body(response)

    def error(self, response: TestResponse, status: int, code: str) -> Mapping[str, object]:
        self.assertEqual(response.status_code, status, response.get_json())
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        found = as_dict(body(response)['error'])
        self.assertEqual((found['status'], found['code']), (status, code))
        return found

    def invalidate(self, key: str, definition: str) -> None:
        """Rewrites a stored concept to read something that does not exist, as a deleted input would."""
        document = definition_to_document(parse_definition(definition).definition)
        with closing(sqlite3.connect(self.store)) as connection:
            connection.execute('UPDATE user_concept SET definition = ? WHERE key = ?', [document, key])
            connection.execute('UPDATE user_concept_revision SET revision = revision + 1')
            connection.commit()

    # check

    def test_a_definition_that_checks_says_what_it_yields(self) -> None:
        response = self.client.post('/concepts/check', json={'definition': INCOME, 'key': None})
        found = body(response)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.assertEqual(
            sorted(found), ['entity', 'errors', 'kind', 'ok', 'readable', 'states', 'unit', 'warnings', 'waves']
        )
        self.assertEqual(
            (found['ok'], found['errors'], found['readable'], found['kind'], found['entity'], found['states']),
            (True, [], INCOME, 'money', 'household', None),
        )
        self.assertEqual(found['unit'], 'per month / residents')
        self.assertEqual(found['waves'], [1, 2, 3, 4])

    def test_a_flag_has_yes_and_no_states(self) -> None:
        found = body(self.client.post('/concepts/check', json={'definition': TEEN, 'key': None}))
        self.assertEqual((found['kind'], found['entity']), ('category', 'person'))
        self.assertEqual([as_dict(state)['key'] for state in as_list(found['states'])], ['yes', 'no'])
        self.assertTrue(all(isinstance(as_dict(state)['label'], str) for state in as_list(found['states'])))

    def test_a_syntax_error_has_a_span_and_everything_else_null(self) -> None:
        found = body(self.client.post('/concepts/check', json={'definition': 'household_income /', 'key': None}))
        self.assertEqual(
            (
                found['ok'],
                found['readable'],
                found['kind'],
                found['unit'],
                found['entity'],
                found['waves'],
                found['states'],
            ),
            (False, None, None, None, None, None, None),
        )
        (error,) = as_list(found['errors'])
        diagnostic = as_dict(error)
        self.assertEqual(sorted(diagnostic), ['concept', 'end', 'message', 'start'])
        self.assertTrue(isinstance(diagnostic['start'], int) and isinstance(diagnostic['end'], int))

    def test_a_definition_with_a_semantic_error_is_readable_but_not_ok(self) -> None:
        found = body(self.client.post('/concepts/check', json={'definition': 'no_such_concept + 1', 'key': None}))
        self.assertEqual((found['ok'], found['kind'], found['waves'], found['states']), (False, None, None, None))
        self.assertEqual(found['readable'], 'no_such_concept + 1')
        self.assertEqual(as_dict(as_list(found['errors'])[0])['concept'], 'no_such_concept')

    def test_a_definition_may_not_read_the_concept_being_edited(self) -> None:
        self.made('my.a', 'age + 1')
        self.made('my.b', 'my.a + 1')
        fresh = body(self.client.post('/concepts/check', json={'definition': 'my.b + 1', 'key': None}))
        self.assertTrue(fresh['ok'])
        cycle = body(self.client.post('/concepts/check', json={'definition': 'my.b + 1', 'key': 'my.a'}))
        self.assertFalse(cycle['ok'])
        self.assertIn('my.a', str(as_dict(as_list(cycle['errors'])[0])['message']))

    def test_a_malformed_check_is_a_400(self) -> None:
        for request in (
            None,
            {'key': None},
            {'definition': 3},
            {'definition': INCOME, 'key': 3},
            {'definition': INCOME, 'x': 1},
        ):
            with self.subTest(request=request):
                self.error(self.client.post('/concepts/check', json=request), 400, 'invalid_request')

    def test_an_over_long_definition_is_an_error_about_the_definition(self) -> None:
        found = body(self.client.post('/concepts/check', json={'definition': 'x' * 4_001, 'key': None}))
        self.assertEqual(found['ok'], False)

    # create and detail

    def test_create_answers_201_with_the_detail(self) -> None:
        response = self.create('my.income_per_capita', INCOME, 'Income per resident', 'per month per resident')
        self.assertEqual((response.status_code, response.headers['Cache-Control']), (201, 'no-store'))
        created = body(response)
        self.assertEqual(
            (
                created['key'],
                created['title'],
                created['provenance'],
                created['definition'],
                created['status'],
                created['issues'],
            ),
            ('my.income_per_capita', 'Income per resident', 'user', INCOME, 'ok', []),
        )
        self.assertEqual(
            (created['kind'], created['entity'], created['unit'], created['waves']),
            ('money', 'household', 'per month per resident', [1, 2, 3, 4]),
        )
        self.assertEqual(body(self.client.get('/concepts/my.income_per_capita')), created)

    def test_the_inferred_unit_is_used_when_none_is_sent(self) -> None:
        self.assertEqual(self.made('my.income', INCOME)['unit'], 'per month / residents')

    def test_a_recode_is_stored_readably(self) -> None:
        created = self.made(
            'my.partnered',
            'recode marital_status:\n  partnered = {married, living_with_partner}\n'
            '  alone = {never_married, widowed, divorced_separated}',
        )
        self.assertEqual((created['kind'], created['status']), ('category', 'ok'))
        self.assertEqual([as_dict(state)['key'] for state in as_list(created['states'])], ['partnered', 'alone'])
        self.assertIn('recode marital_status:', str(created['definition']))

    def test_a_taken_key_is_409_key_taken(self) -> None:
        self.made('my.a', 'age + 1')
        self.error(self.create('my.a', 'age + 2'), 409, 'key_taken')
        self.assertEqual(body(self.client.get('/concepts/my.a'))['definition'], 'age + 1')

    def test_a_definition_with_errors_is_400_with_issues(self) -> None:
        found = self.error(self.create('my.bad', 'no_such_concept + 1'), 400, 'invalid_request')
        (issue,) = as_list(found['issues'])
        self.assertEqual(sorted(as_dict(issue)), ['concept', 'end', 'message', 'start'])
        self.assertEqual(as_dict(issue)['concept'], 'no_such_concept')
        syntax = self.error(self.create('my.bad', 'age +'), 400, 'invalid_request')
        self.assertTrue(isinstance(as_dict(as_list(syntax['issues'])[0])['start'], int))
        self.assertEqual(self.client.get('/concepts/my.bad').status_code, 404)

    def test_a_bad_key_or_title_is_400(self) -> None:
        for key, title in (
            ('income', 'T'),
            ('my.Income', 'T'),
            ('my.', 'T'),
            ('my.' + 'x' * 46, 'T'),
            ('my.ok', ''),
            ('my.ok', 'x' * 81),
        ):
            with self.subTest(key=key, title=title):
                self.error(self.create(key, 'age + 1', title), 400, 'invalid_request')

    def test_a_malformed_create_is_400(self) -> None:
        good = {'key': 'my.a', 'title': 'T', 'definition': 'age + 1', 'unit': None, 'note': ''}
        for request in (
            None,
            {**good, 'x': 1},
            {k: v for k, v in good.items() if k != 'note'},
            {k: v for k, v in good.items() if k != 'unit'},
            {**good, 'title': 3},
            {**good, 'unit': 3},
            {**good, 'definition': None},
        ):
            with self.subTest(request=request):
                self.error(self.client.post('/concepts', json=request), 400, 'invalid_request')

    # list, search and detail

    def test_the_list_of_user_concepts(self) -> None:
        self.made('my.income', INCOME, title='Income', unit='per head')
        self.made('my.teen', TEEN, title='Teen')
        response = self.client.get('/concepts?provenance=user')
        self.assertEqual((response.status_code, response.headers['Cache-Control']), (200, 'no-store'))
        listed = as_list(body(response)['concepts'])
        self.assertEqual([as_dict(item)['key'] for item in listed], ['my.income', 'my.teen'])
        first = as_dict(listed[0])
        self.assertEqual(
            sorted(first), ['entity', 'issues', 'key', 'kind', 'status', 'title', 'unit', 'updated', 'waves']
        )
        self.assertEqual(
            (
                first['title'],
                first['kind'],
                first['unit'],
                first['entity'],
                first['waves'],
                first['status'],
                first['issues'],
            ),
            ('Income', 'money', 'per head', 'household', [1, 2, 3, 4], 'ok', []),
        )
        self.assertIsInstance(first['updated'], str)

    def test_the_list_is_empty_without_user_concepts_and_needs_the_provenance(self) -> None:
        self.assertEqual(body(self.client.get('/concepts?provenance=user')), {'concepts': []})
        for query in ('', '?provenance=curated', '?provenance=automatic'):
            with self.subTest(query=query):
                self.error(self.client.get(f'/concepts{query}'), 400, 'invalid_request')

    def test_search_lists_user_concepts_after_curated_ones(self) -> None:
        self.made('my.income_idea', INCOME, title='Income idea')
        found = as_list(self.client.get('/concepts/search?q=income&limit=100').get_json())
        keys = [str(as_dict(item)['key']) for item in found]
        provenances = [as_dict(item)['provenance'] for item in found]
        self.assertIn('my.income_idea', keys)
        self.assertEqual(provenances[keys.index('my.income_idea')], 'user')
        self.assertLess(provenances.index('curated'), keys.index('my.income_idea'))
        self.assertLess(keys.index('my.income_idea'), provenances.index('automatic'))

    def test_the_detail_of_a_curated_concept_gains_the_new_fields(self) -> None:
        sourced = body(self.client.get('/concepts/age'))
        self.assertEqual(
            (sourced['provenance'], sourced['definition'], sourced['status'], sourced['issues']),
            ('curated', None, 'ok', []),
        )
        self.assertIn('bindings', sourced)
        derived = body(self.client.get('/concepts/income_per_capita'))
        self.assertEqual((derived['provenance'], derived['definition'], derived['status']), ('curated', INCOME, 'ok'))
        automatic = body(self.client.get('/concepts/adult.a_asacc'))
        self.assertEqual((automatic['provenance'], automatic['definition']), ('automatic', None))

    def test_an_invalid_user_concept_is_listed_and_shown_with_its_issues(self) -> None:
        self.made('my.broken', 'age + 1', title='Broken')
        self.invalidate('my.broken', 'no_such_concept + 1')
        listed = as_dict(as_list(body(self.client.get('/concepts?provenance=user'))['concepts'])[0])
        self.assertEqual(
            (listed['key'], listed['status'], listed['kind'], listed['entity'], listed['waves']),
            ('my.broken', 'invalid', None, None, []),
        )
        issue = as_dict(as_list(listed['issues'])[0])
        self.assertIn('no_such_concept', str(issue['message']))
        detail = body(self.client.get('/concepts/my.broken'))
        self.assertEqual(
            (detail['key'], detail['title'], detail['provenance'], detail['status'], detail['kind'], detail['entity']),
            ('my.broken', 'Broken', 'user', 'invalid', None, None),
        )
        self.assertEqual(detail['definition'], 'no_such_concept + 1')
        self.assertEqual(detail['issues'], listed['issues'])
        searched = as_list(self.client.get('/concepts/search?q=broken').get_json())
        self.assertNotIn('my.broken', [as_dict(item)['key'] for item in searched])

    def test_an_invalid_concept_can_be_saved_with_a_definition_that_fixes_it(self) -> None:
        self.made('my.broken', 'age + 1')
        self.invalidate('my.broken', 'no_such_concept + 1')
        fixed = self.client.patch('/concepts/my.broken', json={'definition': 'age + 2'})
        self.assertEqual(fixed.status_code, 200, fixed.get_json())
        self.assertEqual((body(fixed)['status'], body(fixed)['issues']), ('ok', []))

    # the moved read routes

    def test_the_moved_routes_answer_as_before(self) -> None:
        self.assertEqual(self.client.get('/concepts/nope').status_code, 404)
        self.assertEqual(
            body(self.client.get('/concepts/nope')),
            {'error': {'status': 404, 'message': "No concept is called 'nope'."}},
        )
        self.assertEqual(
            body(self.client.get('/concepts/nope/coverage')),
            {'error': {'status': 404, 'message': "No concept is called 'nope'."}},
        )
        coverage = body(self.client.get('/concepts/age/coverage'))
        self.assertEqual(
            (coverage['key'], [as_dict(entry)['wave'] for entry in as_list(coverage['waves'])]), ('age', [1, 2, 3, 4])
        )
        self.assertEqual(self.client.get('/concepts/search?limit=101').status_code, 400)
        self.assertEqual(self.client.get('/concepts/search?limit=0').status_code, 400)
        self.assertEqual(self.client.get('/concepts/search?q=' + 'x' * 161).status_code, 400)
        self.assertEqual(len(as_list(self.client.get('/concepts/search?q=age&limit=3').get_json())), 3)

    def test_a_user_concept_has_coverage(self) -> None:
        self.made('my.teen', TEEN)
        coverage = body(self.client.get('/concepts/my.teen/coverage'))
        self.assertEqual([as_dict(entry)['wave'] for entry in as_list(coverage['waves'])], [1, 2, 3, 4])

    # change

    def test_patch_changes_the_fields_sent(self) -> None:
        self.made('my.a', 'age + 1', title='Old', unit='years', note='before')
        response = self.client.patch('/concepts/my.a', json={'title': 'New'})
        self.assertEqual((response.status_code, response.headers['Cache-Control']), (200, 'no-store'))
        changed = body(response)
        self.assertEqual(
            (changed['title'], changed['definition'], changed['unit'], changed['note']),
            ('New', 'age + 1', 'years', 'before'),
        )
        again = body(
            self.client.patch('/concepts/my.a', json={'definition': 'age + 2', 'unit': 'months', 'note': 'after'})
        )
        self.assertEqual(
            (again['title'], again['definition'], again['unit'], again['note']), ('New', 'age + 2', 'months', 'after')
        )
        self.assertEqual(body(self.client.get('/concepts/my.a')), again)

    def test_patch_with_a_null_unit_goes_back_to_the_inferred_unit(self) -> None:
        self.made('my.inferred', 'age + 1')
        inferred = body(self.client.get('/concepts/my.inferred'))['unit']
        self.made('my.a', 'age + 1', unit='decades')
        changed = body(self.client.patch('/concepts/my.a', json={'unit': None}))
        self.assertEqual(changed['unit'], inferred)
        self.assertNotEqual(changed['unit'], 'decades')

    def test_patch_with_a_bad_definition_is_400_with_issues_and_changes_nothing(self) -> None:
        self.made('my.a', 'age + 1')
        found = self.error(self.client.patch('/concepts/my.a', json={'definition': 'age +'}), 400, 'invalid_request')
        self.assertTrue(as_list(found['issues']))
        self.assertEqual(body(self.client.get('/concepts/my.a'))['definition'], 'age + 1')

    def test_patch_cannot_change_a_curated_or_automatic_concept(self) -> None:
        for key in ('age', 'income_per_capita', 'adult.a_asacc'):
            with self.subTest(key=key):
                found = self.error(self.client.patch(f'/concepts/{key}', json={'title': 'X'}), 400, 'invalid_request')
                self.assertEqual(found['message'], 'Only your own concepts can be changed.')

    def test_patch_of_a_missing_concept_is_404(self) -> None:
        self.error(self.client.patch('/concepts/my.nope', json={'title': 'X'}), 404, 'concept_not_found')
        self.error(self.client.patch('/concepts/nope', json={'title': 'X'}), 404, 'concept_not_found')

    def test_a_malformed_patch_is_400(self) -> None:
        self.made('my.a', 'age + 1')
        for request in (None, {}, {'key': 'my.b'}, {'title': 3}, {'definition': 3}, {'unit': 3}, {'note': 3}):
            with self.subTest(request=request):
                self.error(self.client.patch('/concepts/my.a', json=request), 400, 'invalid_request')

    def test_a_changed_definition_is_live_for_rules(self) -> None:
        self.made('my.a', 'age + 1')
        before = body(self.client.post('/rules/check', json={'text': 'my.a > 100', 'wave': 1}))
        self.client.patch('/concepts/my.a', json={'definition': 'age + 100'})
        after = body(self.client.post('/rules/check', json={'text': 'my.a > 100', 'wave': 1}))
        self.assertEqual((before['ok'], after['ok']), (True, True))
        self.assertGreater(int(str(after['count'])), int(str(before['count'])))

    # delete

    def test_delete_answers_204_and_then_404(self) -> None:
        self.made('my.a', 'age + 1')
        deleted = self.client.delete('/concepts/my.a')
        self.assertEqual((deleted.status_code, deleted.data, deleted.headers['Cache-Control']), (204, b'', 'no-store'))
        self.error(self.client.delete('/concepts/my.a'), 404, 'concept_not_found')
        self.assertEqual(self.client.get('/concepts/my.a').status_code, 404)

    def test_delete_is_refused_while_another_concept_reads_it(self) -> None:
        self.made('my.a', 'age + 1')
        self.made('my.b', 'my.a + 1')
        self.made('my.c', 'my.a * 2')
        found = self.error(self.client.delete('/concepts/my.a'), 409, 'concept_in_use')
        self.assertEqual(found['dependents'], ['my.b', 'my.c'])
        self.assertEqual(self.client.get('/concepts/my.a').status_code, 200)
        self.assertEqual(self.client.delete('/concepts/my.b').status_code, 204)
        self.assertEqual(self.client.delete('/concepts/my.c').status_code, 204)
        self.assertEqual(self.client.delete('/concepts/my.a').status_code, 204)

    def test_a_curated_or_automatic_concept_cannot_be_deleted(self) -> None:
        for key in ('age', 'adult.a_asacc'):
            with self.subTest(key=key):
                self.error(self.client.delete(f'/concepts/{key}'), 400, 'invalid_request')
        self.error(self.client.delete('/concepts/nope'), 404, 'concept_not_found')
