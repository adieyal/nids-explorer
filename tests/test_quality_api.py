"""The data-quality routes, the timeline's flags and the catalogue's flag definitions on the real dataset
(docs/design/phase7.md §4.4, §4.6)."""

import json
from pathlib import Path
import tempfile
from typing import ClassVar
import unittest

from flask import Flask

from explorer.app import create_app

type Json = dict[str, Json] | list[Json] | str | int | float | bool | None

FIXTURES = Path(__file__).parent / 'fixtures' / 'phase7'
FLAG_KEYS = ['education_regressed', 'reported_gender_changed', 'birth_year_shifted']
UNFLAGGED_PID = 401800


def fixture(name: str) -> Json:
    loaded: Json = json.loads((FIXTURES / f'{name}.json').read_text(encoding='utf-8'))
    return loaded


def kind(value: Json) -> str:
    return 'number' if isinstance(value, int | float) and not isinstance(value, bool) else type(value).__name__


def conforms(real: Json, expected: Json, path: str = '') -> list[str]:
    """What differs in shape: dict keys, scalar kinds, and list elements, each of which must match some fixture
    element. The timeline's `concepts` map is keyed by data, so its keys are not compared."""
    if isinstance(expected, dict):
        if not isinstance(real, dict):
            return [f'{path}: {kind(real)}, expected an object']
        if path.endswith('concepts'):
            return []
        if set(real) != set(expected):
            return [f'{path}: keys {sorted(real)}, expected {sorted(expected)}']
        return [problem for key in real for problem in conforms(real[key], expected[key], f'{path}.{key}')]
    if isinstance(expected, list):
        if not isinstance(real, list):
            return [f'{path}: {kind(real)}, expected a list']
        return [
            f'{path}[{index}]: {item!r} fits no fixture element'
            for index, item in enumerate(real)
            if all(conforms(item, example, f'{path}[]') for example in expected)
        ]
    return [] if kind(real) == kind(expected) else [f'{path}: {kind(real)}, expected {kind(expected)}']


def mapping(value: Json) -> dict[str, Json]:
    assert isinstance(value, dict)
    return value


def items(value: Json) -> list[Json]:
    assert isinstance(value, list)
    return value


def number(value: Json) -> int:
    assert isinstance(value, int) and not isinstance(value, bool)
    return value


class QualityRouteTests(unittest.TestCase):
    directory: ClassVar[tempfile.TemporaryDirectory[str]]
    app: ClassVar[Flask]

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.app = create_app(Path(cls.directory.name) / 'cohorts.sqlite')
        cls.app.testing = True

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def get(self, url: str, status: int = 200) -> dict[str, Json]:
        response = self.app.test_client().get(url)
        self.assertEqual(status, response.status_code, f'{url}: {response.get_data(as_text=True)[:200]}')
        return mapping(response.get_json())

    def counts(self, payload: dict[str, Json]) -> dict[str, tuple[int, int]]:
        return {
            str(mapping(flag)['key']): (number(mapping(flag)['flagged']), number(mapping(flag)['checked']))
            for flag in items(payload['flags'])
        }

    def test_counts_have_the_fixture_shape_and_cover_the_wave_population(self) -> None:
        payload = self.get('/quality?wave=1')
        self.assertEqual([], conforms(payload, fixture('quality')))
        self.assertEqual(31141, payload['size'])
        self.assertEqual(FLAG_KEYS, list(self.counts(payload)))
        for flagged, checked in self.counts(payload).values():
            self.assertLessEqual(flagged, checked)
            self.assertLessEqual(checked, 31141)

    def test_a_cohort_narrows_the_counts(self) -> None:
        created = self.app.test_client().post(
            '/cohorts', json={'name': 'Women', 'kind': 'dynamic', 'wave': 1, 'filters': ['gender:female']}
        )
        self.assertEqual(201, created.status_code, created.get_json())
        cohort = mapping(created.get_json())['id']
        everyone = self.counts(self.get('/quality?wave=1'))
        women = self.get(f'/quality?cohort={cohort}')
        self.assertLess(number(women['size']), 31141)
        for key, (flagged, checked) in self.counts(women).items():
            self.assertLessEqual(flagged, everyone[key][0])
            self.assertLess(checked, everyone[key][1])
        filtered = self.get('/quality?wave=1&f=gender:female')
        self.assertEqual(women['size'], filtered['size'])
        self.assertEqual(self.counts(women), self.counts(filtered))

    def test_people_are_paged_by_forty_in_ascending_order(self) -> None:
        flagged = self.counts(self.get('/quality?wave=1'))['education_regressed'][0]
        first = self.get('/quality/education_regressed/people?wave=1')
        self.assertEqual([], conforms(first, fixture('quality_people')))
        self.assertEqual((flagged, 1, -(-flagged // 40)), (first['total'], first['page'], first['pages']))
        pids = [number(items(row)[0]) for row in items(first['people'])]
        self.assertEqual((40, sorted(pids)), (len(pids), pids))
        last = self.get('/quality/education_regressed/people?wave=1&page=9999')
        self.assertEqual(first['pages'], last['page'])
        self.assertEqual(flagged - 40 * (number(first['pages']) - 1), len(items(last['people'])))

    def test_errors(self) -> None:
        self.assertEqual(404, mapping(self.get('/quality/nope/people?wave=1', 404)['error'])['status'])
        self.get('/quality', 400)
        self.get('/quality/education_regressed/people?wave=1&page=0', 400)

    def test_the_timeline_lists_raised_flags_with_cells(self) -> None:
        payload = self.get('/people/314585/timeline')
        self.assertEqual([], conforms(payload, fixture('timeline_flags')))
        self.assertEqual(
            [
                {
                    'key': 'education_regressed',
                    'concept': 'highest_education',
                    'pairs': [[1, 2], [1, 3], [1, 4]],
                    'cells': ['grade_1', 'no_schooling', 'no_schooling', 'no_schooling'],
                }
            ],
            payload['flags'],
        )
        self.assertEqual([], self.get(f'/people/{UNFLAGGED_PID}/timeline')['flags'])

    def test_the_catalogue_carries_the_flag_definitions(self) -> None:
        version = self.get('/metadata')['version']
        catalogue = self.get(f'/metadata/{version}')
        flags = [mapping(flag) for flag in items(catalogue['quality_flags'])]
        self.assertEqual(FLAG_KEYS, [flag['key'] for flag in flags])
        self.assertEqual([{'key', 'title', 'description', 'rule', 'concept'}] * 3, [set(flag) for flag in flags])


if __name__ == '__main__':
    unittest.main()
