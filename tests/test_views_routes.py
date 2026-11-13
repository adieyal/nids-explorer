"""The saved-views JSON routes (docs/design/phase4.md §7.5) over a temporary user store."""

from pathlib import Path
import tempfile
import unittest

from flask.testing import FlaskClient

from explorer.app import create_app


class ViewRouteTests(unittest.TestCase):
    client: FlaskClient

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.client = create_app(Path(cls.directory.name) / 'cohorts.sqlite').test_client()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def tearDown(self) -> None:
        for view in self.client.get('/views').get_json()['views']:
            self.client.delete(f'/views/{view["id"]}')

    def create(self, name: str, params: list[list[str]]) -> dict[str, object]:
        response = self.client.post('/views', json={'name': name, 'page': 'overview', 'params': params})
        self.assertEqual(response.status_code, 201, response.get_json())
        body: dict[str, object] = response.get_json()
        return body

    def test_create_list_update_and_delete(self) -> None:
        view = self.create('Work', [['wave', '2'], ['c', 'employment_status:by=gender']])
        self.assertEqual(sorted(view), ['id', 'issues', 'name', 'page', 'params', 'updated'])
        self.assertEqual(
            (view['name'], view['page'], view['params'], view['issues']),
            ('Work', 'overview', [['wave', '2'], ['c', 'employment_status:by=gender']], []),
        )
        listed = self.client.get('/views?page=overview')
        self.assertEqual(listed.headers['Cache-Control'], 'no-store')
        self.assertEqual(listed.get_json(), {'views': [view]})
        self.assertEqual(self.client.get('/views?page=transitions').get_json(), {'views': []})
        patched = self.client.patch(f'/views/{view["id"]}', json={'name': 'Jobs', 'params': [['c', '']]})
        self.assertEqual(patched.status_code, 200)
        self.assertEqual((patched.get_json()['name'], patched.get_json()['params']), ('Jobs', [['c', '']]))
        deleted = self.client.delete(f'/views/{view["id"]}')
        self.assertEqual((deleted.status_code, deleted.data), (204, b''))
        self.assertEqual(self.client.get('/views').get_json(), {'views': []})
        self.assertNotIn('Set-Cookie', deleted.headers)

    def test_invalid_requests(self) -> None:
        response = self.client.post(
            '/views', json={'name': 'Bad', 'page': 'overview', 'params': [['c', 'nothing_here']]}
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(
            response.get_json(),
            {
                'error': {
                    'status': 400,
                    'code': 'invalid_request',
                    'message': 'The view parameters have problems.',
                    'issues': [{'concept': 'nothing_here', 'message': "No concept is called 'nothing_here'."}],
                }
            },
        )
        for body in (
            None,
            [],
            {'name': 'x', 'page': 'overview'},
            {'name': 'x', 'page': 'people', 'params': []},
            {'name': 'x', 'page': 'overview', 'params': [['c']]},
            {'name': 'x', 'page': 'overview', 'params': [['c', 1]]},
            {'name': 1, 'page': 'overview', 'params': []},
            {'name': 'x', 'page': 'overview', 'params': [], 'cohort': 'abc'},
        ):
            with self.subTest(body=body):
                response = self.client.post('/views', json=body)
                self.assertEqual(response.status_code, 400)
                self.assertEqual(response.get_json()['error']['code'], 'invalid_request')
        self.assertEqual(self.client.get('/views?page=people').status_code, 400)

    def test_not_found_and_name_taken(self) -> None:
        view = self.create('Mine', [])
        self.create('Other', [])
        for response in (
            self.client.patch('/views/missing', json={'name': 'x'}),
            self.client.delete('/views/missing'),
        ):
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.get_json()['error']['code'], 'view_not_found')
        for response in (
            self.client.post('/views', json={'name': 'MINE', 'page': 'overview', 'params': []}),
            self.client.patch(f'/views/{view["id"]}', json={'name': 'other'}),
        ):
            self.assertEqual(response.status_code, 409)
            self.assertEqual(response.get_json()['error']['code'], 'name_taken')


if __name__ == '__main__':
    unittest.main()
