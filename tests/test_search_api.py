"""GET /search on the real dataset against the P7-0 fixtures (docs/design/phase7.md §1.3, §1.5)."""

import json
from pathlib import Path
import tempfile
from typing import ClassVar
import unittest

from flask.testing import FlaskClient

from explorer.app import create_app
from tests.test_quality_api import Json, items, mapping

FIXTURES = Path(__file__).parent / 'fixtures' / 'phase7'


def fixture(name: str) -> dict[str, Json]:
    return mapping(json.loads((FIXTURES / f'{name}.json').read_text(encoding='utf-8')))


def groups(payload: Json) -> dict[str, dict[str, Json]]:
    return {str(mapping(group)['kind']): mapping(group) for group in items(mapping(payload)['groups'])}


class SearchApiTests(unittest.TestCase):
    directory: ClassVar[tempfile.TemporaryDirectory[str]]
    client: ClassVar[FlaskClient]

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.client = create_app(Path(cls.directory.name) / 'cohorts.sqlite', warm=True).test_client()
        for name, kind, wave in (('Low income households', 'dynamic', 2), ('Income top decile, wave 1', 'snapshot', 1)):
            body = {'name': name, 'kind': kind, 'wave': wave, 'filters': ['gender:female']}
            assert cls.client.post('/cohorts', json=body).status_code == 201
        view = {'name': 'Income by wave', 'page': 'overview', 'params': [['c', 'household_income'], ['wave', '2']]}
        assert cls.client.post('/views', json=view).status_code == 201

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def get(self, query: str) -> dict[str, Json]:
        response = self.client.get(f'/search?{query}')
        self.assertEqual(response.status_code, 200, response.get_json())
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        return mapping(response.get_json())

    def test_a_digits_query_reproduces_the_ids_fixture(self) -> None:
        self.assertEqual(self.get('q=4018'), fixture('search_ids'))

    def test_a_text_query_reproduces_the_text_fixture(self) -> None:
        # Cohort and view ids are made by the store; the fixture holds stable stand-ins, matched by name.
        expected = fixture('search_text')
        stand_ins = {
            str(mapping(item)['name']): mapping(item)['id']
            for group in items(expected['groups'])
            for item in items(mapping(group)['items'])
            if mapping(group)['kind'] in ('cohort', 'view')
        }
        payload = self.get('q=inc')
        for group in items(payload['groups']):
            if mapping(group)['kind'] in ('cohort', 'view'):
                for item in items(mapping(group)['items']):
                    self.assertRegex(str(mapping(item)['id']), r'^[0-9a-f]{32}$')
                    mapping(item)['id'] = stand_ins[str(mapping(item)['name'])]
        self.assertEqual(payload, expected)

    def test_cohorts_rank_by_match_class(self) -> None:
        names = [mapping(item)['name'] for item in items(groups(self.get('q=inc'))['cohort']['items'])]
        self.assertEqual(names, ['Income top decile, wave 1', 'Low income households'])  # prefix before words

    def test_an_empty_query_lists_recent_cohorts_and_views(self) -> None:
        payload = self.get('q=%20')
        self.assertEqual(payload['q'], '')
        found = groups(payload)
        self.assertEqual(list(found), ['cohort', 'view'])
        self.assertEqual(
            [mapping(item)['name'] for item in items(found['cohort']['items'])],
            ['Income top decile, wave 1', 'Low income households'],  # most recently updated first
        )

    def test_kinds_and_limit(self) -> None:
        found = groups(self.get('q=inc&kinds=variable,person&limit=50'))
        self.assertEqual(list(found), ['variable'])
        self.assertEqual(len(items(found['variable']['items'])), 50)
        self.assertEqual(self.get('q=zzzz')['groups'], [])

    def test_bad_requests(self) -> None:
        for query in (f'q={"a" * 101}', 'q=inc&kinds=places', 'q=inc&kinds=', 'q=inc&limit=0', 'q=inc&limit=51'):
            response = self.client.get(f'/search?{query}')
            self.assertEqual(response.status_code, 400, query)
            self.assertEqual(mapping(mapping(response.get_json())['error'])['status'], 400)
        self.assertEqual(self.client.get(f'/search?q=%20{"a" * 100}%20').status_code, 200)  # trimmed first


if __name__ == '__main__':
    unittest.main()
