"""Legacy filter URLs return the responses captured before filtering moved onto predicates.

The fixture and its URLs come from `scripts/capture_legacy_filter_goldens.py`, run at d7eac4c. The only differences
allowed are listed in `normalise`; anything else fails with the paths that differ.
"""

from __future__ import annotations

from collections.abc import Iterator
import json
from pathlib import Path
import sys
import tempfile
import unittest

from explorer.app import create_app

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import capture_legacy_filter_goldens as capture  # noqa: E402

FIXTURE = ROOT / 'tests/fixtures/legacy_filter_goldens.json'


def normalise(response: object) -> object:
    """Drop what may change: the catalogue version (concepts.toml changed), the new `predicate` echo, and the overview's
    `summary.charts`, which the page no longer computes (the `/distribution` endpoint serves its charts).

    Since the URL names the cohort (P4-8), pages carry no `active_cohort_id` or `session_revision`. The people, counts
    and CSVs are unchanged.
    """
    if not isinstance(response, dict):
        return response
    body = response.get('body')
    if isinstance(body, dict):
        dropped = ('metadata_version', 'session_revision', 'active_cohort_id')
        body = {key: value for key, value in body.items() if key not in dropped}
        data = body.get('data')
        if isinstance(data, dict):
            data = {key: value for key, value in data.items() if key != 'predicate'}
            summary = data.get('summary')
            if isinstance(summary, dict):
                data = {**data, 'summary': {key: value for key, value in summary.items() if key != 'charts'}}
            body = {**body, 'data': data}
    return {**response, 'body': body}


def differences(expected: object, actual: object, path: str = '') -> Iterator[str]:
    if isinstance(expected, dict) and isinstance(actual, dict):
        for key in sorted(set(expected) | set(actual)):
            if key not in actual:
                yield f'{path}.{key}: missing'
            elif key not in expected:
                yield f'{path}.{key}: added'
            else:
                yield from differences(expected[key], actual[key], f'{path}.{key}')
    elif isinstance(expected, list) and isinstance(actual, list) and len(expected) == len(actual):
        for index, (left, right) in enumerate(zip(expected, actual, strict=True)):
            yield from differences(left, right, f'{path}[{index}]')
    elif expected != actual:
        yield f'{path}: {json.dumps(expected)[:120]} != {json.dumps(actual)[:120]}'


def deleted(url: str) -> bool:
    return url.split('?')[0] in capture.DELETED_ROUTES


def cohort_page(url: str) -> bool:
    """The legacy `/cohort` page and CSV, deleted in phase 3 (PR E); the trajectories routes replaced them."""
    return url.split('?')[0] in ('/cohort', '/cohort.csv')


def live(url: str) -> str:
    path, _, query = capture.current_url(url).partition('?')
    return f'{path.replace("/cohort", "/trajectories")}?{query}'


class LegacyFilterGoldenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.golden = json.loads(FIXTURE.read_text())
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        store = Path(directory.name) / 'cohorts.sqlite'
        capture.create_store(store, cls.golden['saved_cohort']['members'])
        cls.current = capture.capture(store, cls.golden['saved_cohort'])
        cls.client = create_app(store).test_client()

    def test_fixture_covers_the_capture_script(self) -> None:
        self.assertEqual(sorted(self.golden['responses']), sorted(capture.URLS))
        self.assertGreaterEqual(len(capture.URLS), 30)

    def test_legacy_urls_return_the_golden_responses(self) -> None:
        """A URL that named the saved cohort by `cohort_id=` returns the same response when it names it by `cohort=`."""
        for url, expected in self.golden['responses'].items():
            if deleted(url) or cohort_page(url):
                continue
            with self.subTest(url=url):
                found = list(differences(normalise(expected), normalise(self.current['responses'][url])))
                self.assertEqual(found, [], '\n'.join(found[:20]))

    def test_cohort_baselines_have_the_golden_sizes(self) -> None:
        """The golden `/cohort` pages and CSVs count the people of a baseline; the trajectories routes count the same
        people for the same URL, and the trajectories CSV has one row per person and wave like the legacy CSV."""
        checked = 0
        for url, expected in self.golden['responses'].items():
            if not cohort_page(url):
                continue
            with self.subTest(url=url):
                response = self.client.get(live(url))
                self.assertEqual(response.status_code, expected['status'])
                if url.startswith('/cohort.csv'):
                    lines = response.get_data(as_text=True).splitlines()
                    golden = expected['body']
                    count = golden['lines'] if isinstance(golden, dict) else len(golden.splitlines())
                    self.assertEqual(len(lines), count)
                else:
                    self.assertEqual(response.get_json()['size'], expected['body']['data']['history']['size'])
                checked += 1
        self.assertGreaterEqual(checked, 9)

    def test_the_cookie_routes_are_deleted(self) -> None:
        urls = [url for url in capture.URLS if deleted(url)]
        self.assertEqual(len(urls), 2)
        for url in urls:
            with self.subTest(url=url):
                self.assertEqual(self.current['responses'][url]['status'], 404)

    def test_only_the_overview_page_gains_a_predicate(self) -> None:
        for url, response in self.current['responses'].items():
            body = response['body']
            if not isinstance(body, dict) or not isinstance(body.get('data'), dict):
                continue
            with self.subTest(url=url):
                self.assertEqual('predicate' in body['data'], body['page'] == 'overview')


if __name__ == '__main__':
    unittest.main()
