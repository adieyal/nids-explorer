"""Attrition on the real dataset: the reader's classes against the design's wave-1 table, and the `/attrition` route
(docs/design/phase7.md §3.1, §3.3, §3.5)."""

import json
from pathlib import Path
import tempfile
from typing import ClassVar
import unittest

from flask import Flask

from explorer.app import create_app
from explorer.composition import build_concepts, build_distributions, build_trajectories, connect
from explorer.modules.trajectories import CLASS_ORDER, DEFAULT_BASELINE_CONCEPTS, AttritionClass, Cohort
from tests.user_concepts import temp_store_path

type Json = dict[str, Json] | list[Json] | str | int | float | bool | None

FIXTURE = Path(__file__).parent / 'fixtures' / 'phase7' / 'attrition.json'
# The wave-1 baseline (31,141 people) in each later wave, in CLASS_ORDER (§3.1).
WAVE_ONE_BASELINE = {
    2: [22524, 5309, 0, 876, 2409, 23],
    3: [22959, 4388, 122, 1489, 2009, 174],
    4: [22161, 2800, 1796, 2231, 2128, 25],
}


def kind(value: Json) -> str:
    return 'number' if isinstance(value, int | float) and not isinstance(value, bool) else type(value).__name__


def conforms(real: Json, expected: Json, path: str = '') -> list[str]:
    """What differs in shape: dict keys, scalar kinds (None fits any), and list elements, each of which must match
    some fixture element."""
    if isinstance(expected, dict):
        if not isinstance(real, dict):
            return [f'{path}: {kind(real)}, expected an object']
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
    if real is None or expected is None:
        return []
    return [] if kind(real) == kind(expected) else [f'{path}: {kind(real)}, expected {kind(expected)}']


def mapping(value: Json) -> dict[str, Json]:
    assert isinstance(value, dict)
    return value


def items(value: Json) -> list[Json]:
    assert isinstance(value, list)
    return value


class RealAttritionTests(unittest.TestCase):
    def test_the_wave_one_baseline_splits_as_the_design_table(self) -> None:
        connection = connect()
        try:
            concepts = build_concepts(connection, temp_store_path())
            facade = build_trajectories(connection, concepts, build_distributions(connection, concepts))
            found = facade.attrition(Cohort(1, None), 4, ('gender',))
            self.assertEqual(31141, found.size.n)
            self.assertEqual(WAVE_ONE_BASELINE, {wave.wave: [count.n for count in wave.counts] for wave in found.waves})
            (gender,) = found.comparisons
            retained, attrited = (
                sum(getattr(row, side).n for row in gender.rows) + gender.missing[index].n
                for index, side in enumerate(('retained', 'attrited'))
            )
            at_four = WAVE_ONE_BASELINE[4]
            self.assertEqual(
                (
                    at_four[CLASS_ORDER.index(AttritionClass.RETAINED)],
                    at_four[CLASS_ORDER.index(AttritionClass.ATTRITED)],
                ),
                (retained, attrited),
            )
        finally:
            connection.close()


class AttritionRouteTests(unittest.TestCase):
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

    def test_the_default_request_has_the_fixture_shape_and_defaults(self) -> None:
        payload = self.get('/attrition?wave=1')
        expected: Json = json.loads(FIXTURE.read_text(encoding='utf-8'))
        self.assertEqual([], conforms(payload, expected))
        self.assertEqual(
            (1, 4, 31141, None), (payload['baseline_wave'], payload['at'], payload['size'], payload['weighting'])
        )
        self.assertEqual([cls.value for cls in CLASS_ORDER], payload['classes'])
        self.assertEqual(
            list(DEFAULT_BASELINE_CONCEPTS), [mapping(item)['concept'] for item in items(payload['comparisons'])]
        )
        self.assertEqual(
            {wave: counts for wave, counts in WAVE_ONE_BASELINE.items()},
            {mapping(wave)['wave']: mapping(wave)['counts'] for wave in items(payload['waves'])},
        )
        rate = payload['rate']
        assert isinstance(rate, float)
        self.assertAlmostEqual(100 * 2800 / (22161 + 2800), rate)

    def test_class_filters_select_each_expressible_class_at_the_chosen_wave(self) -> None:
        payload = self.get('/attrition?wave=1&at=3&a=gender')
        self.assertEqual(
            {
                'retained': 'interview_outcome:interviewed@3',
                'attrited': 'interview_outcome:refused_not_available,household_non_response,not_located,'
                'moved_outside_sa@3',
                'not_followed': 'interview_outcome:not_tracked,not_co_resident@3',
                'deceased': 'interview_outcome:household_deceased,deceased_this_wave,deceased_prior_wave@3',
                'no_evidence': None,
                'unrecorded': None,
            },
            payload['class_filters'],
        )
        self.assertEqual(['gender'], [mapping(item)['concept'] for item in items(payload['comparisons'])])

    def test_a_filtered_baseline_is_followed(self) -> None:
        payload = self.get('/attrition?wave=1&f=gender:female&a=gender')
        self.assertEqual(['gender:female'], payload['filters'])
        (gender,) = items(payload['comparisons'])
        self.assertEqual(['female'], [mapping(row)['key'] for row in items(mapping(gender)['rows'])])

    def test_errors(self) -> None:
        message = mapping(self.get('/attrition?wave=4', 400)['error'])['message']
        self.assertEqual('There is no later wave to follow these people into.', message)
        for url in (
            '/attrition?wave=2&at=2',
            '/attrition?wave=1&at=5',
            '/attrition?wave=1&at=x',
            '/attrition?wave=1&a=nope',
        ):
            with self.subTest(url=url):
                self.get(url, 400)
        self.get('/attrition?wave=1&' + '&'.join(['a=gender'] * 13), 400)


if __name__ == '__main__':
    unittest.main()
