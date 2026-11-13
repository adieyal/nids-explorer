"""User domains: the sqlite store, the domain operations and their errors, the JSON API and person-page cards."""

from collections.abc import Callable
from pathlib import Path
import sqlite3
import tempfile
import unittest

from flask.testing import FlaskClient

from explorer.app import create_app
from explorer.composition import build_cohorts, build_concepts, build_distributions, build_domains, build_rules, connect
from explorer.modules.cohorts import CohortKind, Definition
from explorer.modules.domains import Domain, DomainConflict, DomainNotFound, InvalidDomain, UserDomain
from explorer.persistence.sqlite.domains import SqliteDomainStore

JSON = {'Accept': 'application/json'}


class StoreTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'cohorts.sqlite'
        self.store = SqliteDomainStore(self.path)

    def test_add_get_replace_and_remove(self) -> None:
        first = self.store.add('Money', ('household_income', 'adult.a_marstt'), Domain.FINANCES)
        second = self.store.add('Other', (), None)
        self.assertEqual((first.number, second.number), (1, 2))
        self.assertEqual(
            self.store.get(1), UserDomain(1, 'Money', ('household_income', 'adult.a_marstt'), Domain.FINANCES)
        )
        self.assertEqual(self.store.all(), (first, second))
        self.assertTrue(self.store.replace(UserDomain(1, 'Cash', ('net_worth',), Domain.FINANCES)))
        self.assertEqual(self.store.get(1), UserDomain(1, 'Cash', ('net_worth',), Domain.FINANCES))
        self.assertFalse(self.store.replace(UserDomain(9, 'Gone', (), None)))
        self.assertTrue(self.store.remove(2))
        self.assertFalse(self.store.remove(2))
        self.assertIsNone(self.store.get(2))
        self.assertEqual(self.store.add('Later', (), None).number, 3)

    def test_names_are_unique_ignoring_case(self) -> None:
        self.store.add('Money', (), None)
        with self.assertRaises(DomainConflict):
            self.store.add('MONEY', (), None)
        other = self.store.add('Other', (), None)
        with self.assertRaises(DomainConflict):
            self.store.replace(UserDomain(other.number, 'money', (), None))

    def test_shares_the_file_with_cohorts(self) -> None:
        survey = connect()
        self.addCleanup(survey.close)
        cohorts = build_cohorts(build_rules(survey, build_concepts(survey)), self.path)
        cohorts.create('Cohort', CohortKind.DYNAMIC, Definition(1, None))
        self.store.add('Money', (), None)
        with sqlite3.connect(self.path) as connection:
            tables = {name for (name,) in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        self.assertLessEqual({'cohort', 'domains'}, tables)
        self.assertEqual(len(cohorts.list()), 1)
        self.assertEqual(len(self.store.all()), 1)


class OperationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection)
        cls.distributions = build_distributions(cls.connection, cls.concepts)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.domains = build_domains(self.concepts, self.distributions, Path(directory.name) / 'cohorts.sqlite')

    def test_list_holds_built_ins_then_user_domains(self) -> None:
        created = self.domains.create_domain('  Mine  ', ['adult.a_marstt', 'marital_status'])
        self.assertEqual((created.id, created.name, created.builtin, created.based_on), ('user-1', 'Mine', False, None))
        listed = self.domains.list_domains()
        self.assertEqual([entry.id for entry in listed], [*Domain, 'user-1'])
        self.assertEqual(listed[3].concepts, ('household_income', 'household_spending', 'net_worth'))
        self.assertTrue(listed[0].builtin)
        self.assertEqual(self.domains.get_domain('user-1'), created)
        self.assertEqual(self.domains.get_domain('finances').name, 'Finances')

    def test_duplicate_keeps_concepts_and_the_built_in_it_is_based_on(self) -> None:
        copy = self.domains.duplicate_domain('finances', 'My finances')
        self.assertEqual(
            (copy.based_on, copy.concepts), (Domain.FINANCES, self.domains.get_domain('finances').concepts)
        )
        again = self.domains.duplicate_domain(copy.id, 'Again')
        self.assertEqual((again.id, again.based_on), ('user-2', Domain.FINANCES))
        with self.assertRaises(DomainNotFound):
            self.domains.duplicate_domain('user-9', 'Nope')

    def test_update_and_delete(self) -> None:
        created = self.domains.create_domain('Mine', ['marital_status'])
        renamed = self.domains.update_domain(created.id, name='MINE', concepts=None)
        self.assertEqual((renamed.name, renamed.concepts), ('MINE', ('marital_status',)))
        changed = self.domains.update_domain(created.id, name=None, concepts=['adult.a_marstt'])
        self.assertEqual((changed.name, changed.concepts), ('MINE', ('adult.a_marstt',)))
        self.domains.delete_domain(created.id)
        with self.assertRaises(DomainNotFound):
            self.domains.get_domain(created.id)
        with self.assertRaises(DomainNotFound):
            self.domains.delete_domain(created.id)

    def test_errors(self) -> None:
        self.domains.create_domain('Mine', [])
        cases: list[tuple[type[Exception], str, Callable[[], object]]] = [
            (InvalidDomain, 'empty name', lambda: self.domains.create_domain('  ', [])),
            (InvalidDomain, 'long name', lambda: self.domains.create_domain('x' * 81, [])),
            (InvalidDomain, 'unknown concept', lambda: self.domains.create_domain('A', ['adult.nope'])),
            (InvalidDomain, 'repeated concept', lambda: self.domains.create_domain('A', ['age', 'age'])),
            (
                InvalidDomain,
                'nothing to change',
                lambda: self.domains.update_domain('user-1', name=None, concepts=None),
            ),
            (DomainConflict, 'taken name', lambda: self.domains.create_domain('mine', [])),
            (DomainConflict, 'built-in title', lambda: self.domains.create_domain('health and WELLBEING', [])),
            (DomainConflict, 'built-in rename', lambda: self.domains.update_domain('work', name='Jobs', concepts=None)),
            (DomainConflict, 'built-in delete', lambda: self.domains.delete_domain('work')),
            (DomainNotFound, 'unknown id', lambda: self.domains.get_domain('user-2')),
            (DomainNotFound, 'malformed id', lambda: self.domains.get_domain('user-01')),
        ]
        for error, label, call in cases:
            with self.subTest(label), self.assertRaises(error):
                call()
        self.assertEqual([entry.name for entry in self.domains.list_domains()][-1], 'Mine')


class ApiTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'cohorts.sqlite'
        self.client: FlaskClient = create_app(self.path).test_client()

    def test_a_concept_that_no_longer_exists_renders_a_card_saying_so(self) -> None:
        # Stored directly: the API refuses unknown concepts, but a concept can disappear after it was added.
        SqliteDomainStore(self.path).add('Old', ('marital_status', 'adult.a_gone'), None)
        response = self.client.get('/people/314585?wave=2&domain=user-1', headers=JSON)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()['data']
        kept, gone = data['indicator_cards']
        self.assertTrue(kept['total'])
        self.assertEqual(
            (gone['indicator_id'], gone['variable_id'], gone['value'], gone['available'], gone['explanation']),
            ('user-1:1', None, 'Concept removed', False, 'This concept no longer exists (adult.a_gone).'),
        )
        self.assertEqual(data['domain_indicators']['user-1:1']['title'], 'adult.a_gone')
        listed = self.client.get('/domains').get_json()
        self.assertEqual(listed[-1]['concepts'], ['marital_status', 'adult.a_gone'])

    def test_create_list_update_and_delete(self) -> None:
        created = self.client.post(
            '/domains', json={'name': 'Mine', 'concepts': ['adult.a_marstt', 'household_income']}
        )
        self.assertEqual(created.status_code, 201)
        expected = {
            'id': 'user-1',
            'name': 'Mine',
            'builtin': False,
            'based_on': None,
            'concepts': ['adult.a_marstt', 'household_income'],
        }
        self.assertEqual(created.get_json(), expected)
        listed = self.client.get('/domains').get_json()
        self.assertEqual(
            listed[0],
            {
                'id': 'education',
                'name': 'Education',
                'builtin': True,
                'based_on': None,
                'concepts': ['highest_education', 'completed_tertiary'],
            },
        )
        self.assertEqual(listed[-1], expected)
        copy = self.client.post('/domains', json={'name': 'Copy', 'duplicate_of': 'work'}).get_json()
        self.assertEqual((copy['id'], copy['based_on']), ('user-2', 'work'))
        updated = self.client.put('/domains/user-1', json={'concepts': ['age']})
        self.assertEqual((updated.status_code, updated.get_json()['concepts']), (200, ['age']))
        self.assertEqual(self.client.delete('/domains/user-1').status_code, 204)
        self.assertEqual([entry['id'] for entry in self.client.get('/domains').get_json()][-1], 'user-2')

    def test_errors_are_json_with_readable_messages(self) -> None:
        self.client.post('/domains', json={'name': 'Mine', 'concepts': []})
        cases = [
            (
                'post',
                '/domains',
                {'name': 'Other', 'concepts': ['adult.nope']},
                400,
                "No concept is called 'adult.nope'.",
            ),
            ('post', '/domains', {'name': 'Other'}, 400, 'Send a name with either concepts or duplicate_of.'),
            ('post', '/domains', {'name': 'Other', 'concepts': [], 'duplicate_of': 'work'}, 400, None),
            ('post', '/domains', {'name': 'Other', 'concepts': 'age'}, 400, 'concepts must be a list of concept keys.'),
            ('post', '/domains', {'name': 3, 'concepts': []}, 400, 'name must be text.'),
            (
                'post',
                '/domains',
                {'name': 'Other', 'concepts': [], 'colour': 'red'},
                400,
                'Unknown domain fields: colour.',
            ),
            ('post', '/domains', ['Other'], 400, 'Send the domain as a JSON object.'),
            ('post', '/domains', {'name': 'MINE', 'concepts': []}, 409, None),
            ('post', '/domains', {'name': 'Work', 'concepts': []}, 409, None),
            ('post', '/domains', {'name': 'Other', 'duplicate_of': 'user-7'}, 404, "No domain has the id 'user-7'."),
            ('put', '/domains/work', {'name': 'Jobs'}, 409, None),
            ('put', '/domains/user-7', {'name': 'Jobs'}, 404, None),
            ('put', '/domains/user-1', {}, 400, 'Give a new name or concept list.'),
            ('delete', '/domains/finances', None, 409, None),
            ('delete', '/domains/user-7', None, 404, None),
        ]
        for method, path, body, status, message in cases:
            with self.subTest(method=method, path=path, body=body):
                response = getattr(self.client, method)(path, json=body)
                self.assertEqual(response.status_code, status)
                error = response.get_json()['error']
                self.assertEqual(error['status'], status)
                self.assertTrue(error['message'])
                if message is not None:
                    self.assertEqual(error['message'], message)

    def test_person_page_builds_cards_for_a_user_domain_with_automatic_concepts(self) -> None:
        concepts = ['marital_status', 'adult.a_marstt', 'household_derived.hhincome', 'adult.a_em1inc']
        self.client.post('/domains', json={'name': 'Mine', 'concepts': concepts})
        response = self.client.get('/people/314585?wave=2&domain=user-1', headers=JSON)
        self.assertEqual(response.status_code, 200)
        data = response.get_json()['data']
        self.assertEqual((data['selected_domain'], data['navigation_context']['domain']), ('user-1', 'user-1'))
        cards = data['indicator_cards']
        self.assertEqual([card['indicator_id'] for card in cards], [f'user-1:{index}' for index in range(4)])
        self.assertEqual(sorted(data['domain_indicators']), [card['indicator_id'] for card in cards])
        self.assertEqual(data['domain_indicators']['user-1:1']['title'], 'b4 - Marital status')
        self.assertEqual(data['domain_indicators']['user-1:2']['measure'], 'number')
        self.assertEqual([tab['id'] for tab in data['domain_tabs']], [*Domain, 'user-1'])
        curated, automatic, income, pay = cards
        self.assertEqual(automatic['variable_id'], '2:adult:w2_a_marstt')
        self.assertEqual((automatic['total'], automatic['excluded']), (curated['total'], curated['excluded']))
        self.assertEqual(automatic['same_percent'], curated['same_percent'])
        self.assertEqual(
            [bar['count'] for bar in automatic['categories']], [bar['count'] for bar in curated['categories']]
        )
        self.assertEqual(income['variable_id'], '2:household_derived:w2_hhincome')
        self.assertIsNotNone(income['numeric'])
        self.assertTrue(pay['population'].startswith('Wave 2'))
        built_in = self.client.get('/people/314585?wave=2&domain=family', headers=JSON).get_json()['data']
        self.assertEqual(built_in['domain_tabs'], data['domain_tabs'])
        self.assertEqual(self.client.get('/people/314585?domain=user-9', headers=JSON).status_code, 400)


if __name__ == '__main__':
    unittest.main()
