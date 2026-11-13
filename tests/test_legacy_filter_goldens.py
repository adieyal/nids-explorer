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

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))

import capture_legacy_filter_goldens as capture  # noqa: E402

FIXTURE = ROOT / 'tests/fixtures/legacy_filter_goldens.json'


def normalise(response: object) -> object:
    """Drop what may change: the catalogue version (concepts.toml changed), the new `predicate` echo, and chart
    drill-downs, whose legacy `changes` became `f=` `filters` (checked by `test_legacy_filters`)."""
    if not isinstance(response, dict):
        return response
    body = response.get('body')
    if isinstance(body, dict):
        body = {key: value for key, value in body.items() if key != 'metadata_version'}
        data = body.get('data')
        if isinstance(data, dict):
            data = {key: value for key, value in data.items() if key != 'predicate'}
            summary = data.get('summary')
            if isinstance(summary, dict):
                charts = [
                    {
                        **chart,
                        'bars': [
                            {key: value for key, value in bar.items() if key not in ('changes', 'filters')}
                            for bar in chart['bars']
                        ],
                    }
                    for chart in summary['charts']
                ]
                data = {**data, 'summary': {**summary, 'charts': charts}}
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


class LegacyFilterGoldenTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.golden = json.loads(FIXTURE.read_text())
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        store = Path(directory.name) / 'cohorts.sqlite'
        capture.create_store(store, cls.golden['saved_cohort']['members'])
        cls.current = capture.capture(store, cls.golden['saved_cohort'])

    def test_fixture_covers_the_capture_script(self) -> None:
        self.assertEqual(sorted(self.golden['responses']), sorted(capture.URLS))
        self.assertGreaterEqual(len(capture.URLS), 30)

    def test_legacy_urls_return_the_golden_responses(self) -> None:
        for url, expected in self.golden['responses'].items():
            with self.subTest(url=url):
                found = list(differences(normalise(expected), normalise(self.current['responses'][url])))
                self.assertEqual(found, [], '\n'.join(found[:20]))

    def test_saving_from_legacy_fields_stores_the_golden_members(self) -> None:
        self.assertEqual(self.current['saves'], self.golden['saves'])

    def test_only_overview_and_cohort_pages_gain_a_predicate(self) -> None:
        for url, response in self.current['responses'].items():
            body = response['body']
            if not isinstance(body, dict) or not isinstance(body.get('data'), dict):
                continue
            with self.subTest(url=url):
                self.assertEqual('predicate' in body['data'], body['page'] in ('overview', 'cohort'))


if __name__ == '__main__':
    unittest.main()
