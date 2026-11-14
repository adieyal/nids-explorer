"""The phase 7 payload fixtures (docs/design/phase7.md §7, P7-0) are complete and internally consistent.

Frontend and backend PRs build against tests/fixtures/phase7/*.json in parallel, so each file must agree with itself:
totals with their parts, unweighted `n` with the weighting block, pages with totals, links with the rule they name.
Weighted estimates are rounded one by one, so a sum of estimates may differ from the rounded total by its term count.
"""

import json
import math
from pathlib import Path
import re
import unittest

type Json = dict[str, 'Json'] | list['Json'] | str | int | float | bool | None
type Payload = dict[str, Json]

FIXTURES = Path(__file__).parent / 'fixtures' / 'phase7'
NAMES = (
    'search_text',
    'search_ids',
    'distribution_weighted',
    'crosstab_weighted',
    'trajectories_matrix_weighted',
    'trajectories_sankey_weighted',
    'attrition',
    'attrition_weighted',  # captured from the real API in P7-W3
    'quality',
    'quality_people',
    'timeline_flags',
    'unweighted_baseline',  # route to [status, sha256]: the responses before `weights` existed (P7-W3)
)
HOUSEHOLD_RANGES = {1: (101012, 175202), 2: (210000, 221081), 3: (300000, 310246), 4: (400000, 415155)}
CLASSES = ['retained', 'attrited', 'not_followed', 'deceased', 'no_evidence', 'unrecorded']
FLAG_KEYS = ['education_regressed', 'reported_gender_changed', 'birth_year_shifted']
WEIGHTING_KEYS = {'kind', 'concept', 'wave', 'unit', 'covered', 'uncovered', 'population'}


def load(name: str) -> Payload:
    return mapping(json.loads((FIXTURES / f'{name}.json').read_text(encoding='utf-8')))


def mapping(value: Json) -> Payload:
    assert isinstance(value, dict)
    return value


def items(value: Json) -> list[Json]:
    assert isinstance(value, list)
    return value


def number(value: Json) -> int:
    assert isinstance(value, int) and not isinstance(value, bool)
    return value


def real(value: Json) -> float:
    assert isinstance(value, int | float) and not isinstance(value, bool)
    return float(value)


def numbers(value: Json) -> list[int]:
    return [number(item) for item in items(value)]


def text(value: Json) -> str:
    assert isinstance(value, str)
    return value


class Case(unittest.TestCase):
    def assertEstimate(self, total: Json, parts: list[int], message: str = '') -> None:
        self.assertLessEqual(abs(number(total) - sum(parts)), max(1, len(parts)), message)

    def assertWeighting(self, block: Json, kind: str, concept: str) -> Payload:
        weighting = mapping(block)
        self.assertEqual(WEIGHTING_KEYS, set(weighting))
        self.assertEqual((kind, concept), (weighting['kind'], weighting['concept']))
        self.assertIn(weighting['unit'], ('people', 'households'))
        self.assertGreater(number(weighting['covered']), 0)
        self.assertGreaterEqual(number(weighting['uncovered']), 0)
        return weighting


class EveryFixtureTests(Case):
    def test_every_named_fixture_exists_and_parses(self) -> None:
        self.assertEqual(set(NAMES), {path.stem for path in FIXTURES.glob('*.json')})
        for name in NAMES:
            with self.subTest(name=name):
                self.assertTrue(load(name))


def normalise(value: str) -> str:
    return ' '.join(value.casefold().split())


def matches(query: str, value: str) -> bool:
    """The weakest match class: the query occurs in the text, or every query word prefixes a word of it."""
    query, value = normalise(query), normalise(value)
    words = [word for word in re.split(r'[^0-9a-z]+', value) if word]
    return query in value or all(any(word.startswith(part) for word in words) for part in query.split())


class SearchTests(Case):
    def test_text_groups_follow_the_group_order_and_every_item_matches(self) -> None:
        payload = load('search_text')
        query = text(payload['q'])
        groups = [mapping(group) for group in items(payload['groups'])]
        kinds = [group['kind'] for group in groups]
        self.assertEqual(['cohort', 'view', 'concept', 'variable'], kinds)
        fields = {
            'cohort': ({'id', 'name', 'kind', 'wave'}, ('name',)),
            'view': ({'id', 'name', 'page', 'params'}, ('name',)),
            'concept': ({'key', 'title', 'kind', 'entity', 'waves'}, ('key', 'title')),
            'variable': ({'module', 'column', 'label', 'waves'}, ('column', 'label')),
        }
        for group in groups:
            keys, searched = fields[text(group['kind'])]
            self.assertIsInstance(group['more'], bool)
            self.assertTrue(0 < len(items(group['items'])) <= 5)
            for item in map(mapping, items(group['items'])):
                with self.subTest(kind=group['kind'], item=item):
                    self.assertEqual(keys, set(item))
                    self.assertTrue(any(matches(query, text(item[field])) for field in searched))
                    if 'waves' in item:
                        waves = numbers(item['waves'])
                        self.assertEqual(sorted(set(waves)), waves)
                        self.assertTrue(set(waves) <= {1, 2, 3, 4})
                    if group['kind'] == 'cohort':
                        self.assertIn(item['kind'], ('dynamic', 'snapshot'))
                    if group['kind'] == 'view':
                        self.assertTrue(all(len(items(pair)) == 2 for pair in items(item['params'])))

    def test_id_groups_are_prefix_matches_in_ascending_order(self) -> None:
        payload = load('search_ids')
        query = text(payload['q'])
        self.assertTrue(query.isdecimal())
        groups = {text(mapping(group)['kind']): mapping(group) for group in items(payload['groups'])}
        self.assertEqual(['person', 'household'], list(groups))
        people = [mapping(item) for item in items(groups['person']['items'])]
        pids = [number(person['pid']) for person in people]
        self.assertEqual(sorted(pids), pids)
        for person in people:
            self.assertEqual({'pid', 'gender', 'born', 'waves'}, set(person))
            self.assertTrue(str(person['pid']).startswith(query) and len(str(person['pid'])) == 6)
            self.assertIn(person['gender'], ('male', 'female', None))
        households = [mapping(item) for item in items(groups['household']['items'])]
        hhids = [number(household['hhid']) for household in households]
        self.assertEqual(sorted(hhids), hhids)
        for household in households:
            self.assertEqual({'wave', 'hhid', 'residents'}, set(household))
            low, high = HOUSEHOLD_RANGES[number(household['wave'])]
            self.assertTrue(low <= number(household['hhid']) <= high and str(household['hhid']).startswith(query))


class WeightedChartTests(Case):
    def test_the_weighted_distribution_adds_up(self) -> None:
        payload = load('distribution_weighted')
        bars = [mapping(bar) for bar in items(payload['bars'])]
        self.assertEqual({'key', 'label', 'count', 'n', 'percent', 'filters'}, set(bars[0]))
        counts = [number(bar['count']) for bar in bars]
        self.assertEstimate(payload['total'], counts)
        self.assertEqual(number(payload['n']), sum(number(bar['n']) for bar in bars))
        for bar in bars:
            self.assertAlmostEqual(real(bar['percent']), 100 * number(bar['count']) / number(payload['total']), 2)
        missing, missing_n = mapping(payload['missing']), mapping(payload['missing_n'])
        self.assertEqual(set(missing), set(missing_n))
        weighting = self.assertWeighting(payload['weighting'], 'cs', 'household_weight')
        self.assertEqual(number(weighting['covered']), number(payload['n']) + sum(map(number, missing_n.values())))
        self.assertEstimate(weighting['population'], [number(payload['total']), *map(number, missing.values())])

    def test_the_weighted_crosstab_adds_up(self) -> None:
        payload = load('crosstab_weighted')
        cells = [[mapping(cell) for cell in items(line)] for line in items(payload['cells'])]
        self.assertEqual({'count', 'n', 'row_percent', 'filters'}, set(cells[0][0]))
        row_totals, column_totals = numbers(payload['row_totals']), numbers(payload['column_totals'])
        for line, total in zip(cells, row_totals, strict=True):
            self.assertEstimate(total, [number(cell['count']) for cell in line])
            for cell in line:
                self.assertAlmostEqual(real(cell['row_percent']), 100 * number(cell['count']) / total, 2)
        for index, total in enumerate(column_totals):
            self.assertEstimate(total, [number(line[index]['count']) for line in cells])
        self.assertEstimate(payload['total'], row_totals)
        self.assertEqual(numbers(payload['row_n']), [sum(number(cell['n']) for cell in line) for line in cells])
        column_n = [sum(number(line[index]['n']) for line in cells) for index in range(len(column_totals))]
        self.assertEqual(numbers(payload['column_n']), column_n)
        self.assertEqual(number(payload['n']), sum(numbers(payload['row_n'])))
        weighting = self.assertWeighting(payload['weighting'], 'cs', 'household_weight')
        self.assertGreaterEqual(number(weighting['covered']), number(payload['n']))


class WeightedTrajectoryTests(Case):
    def setUp(self) -> None:
        self.matrix = load('trajectories_matrix_weighted')
        self.sankey = load('trajectories_sankey_weighted')
        self.waves = [mapping(wave) for wave in items(self.matrix['waves'])]

    def test_both_views_share_one_weighted_header(self) -> None:
        for key in ('concept', 'binning', 'baseline_wave', 'size', 'n', 'weighting', 'states', 'waves', 'filters'):
            self.assertEqual(self.matrix[key], self.sankey[key], key)
        weighting = self.assertWeighting(self.matrix['weighting'], 'cs', 'household_weight')
        self.assertEqual(self.matrix['baseline_wave'], weighting['wave'])
        self.assertEqual((self.matrix['n'], self.matrix['size']), (weighting['covered'], weighting['population']))

    def test_every_wave_counts_the_covered_cohort(self) -> None:
        states = [mapping(state) for state in items(self.matrix['states'])]
        missing = next(index for index, state in enumerate(states) if state['kind'] == 'missing')
        for wave in self.waves:
            counts, n = numbers(wave['counts']), numbers(wave['n'])
            self.assertEqual((len(states), len(states)), (len(counts), len(n)))
            self.assertEstimate(self.matrix['size'], counts)
            self.assertEqual(number(self.matrix['n']), sum(n))
            self.assertEqual(counts[missing], sum(map(number, mapping(wave['missing']).values())))

    def test_the_matrix_rows_and_columns_are_the_wave_counts(self) -> None:
        block = mapping(self.matrix['matrix'])
        first, last = number(block['from']), number(block['to'])
        counts = [numbers(row) for row in items(block['counts'])]
        n = [numbers(row) for row in items(block['n'])]
        source, target = self.waves[first - 1], self.waves[last - 1]
        self.assertEqual(numbers(source['n']), [sum(row) for row in n])
        self.assertEqual(numbers(target['n']), [sum(column) for column in zip(*n, strict=True)])
        for row, total in zip(counts, numbers(source['counts']), strict=True):
            self.assertEstimate(total, row)
        for row, percents in zip(counts, items(block['row_percent']), strict=True):
            for count, percent in zip(row, items(percents), strict=True):
                self.assertTrue(percent is None if not sum(row) else abs(real(percent) - 100 * count / sum(row)) < 0.01)

    def test_the_flows_carry_the_wave_counts(self) -> None:
        flows = [numbers(flow) for flow in items(self.sankey['flows'])]
        self.assertTrue(all(len(flow) == 5 for flow in flows))
        for position in range(3):
            wave, following = self.waves[position], self.waves[position + 1]
            out = [0] * len(numbers(wave['n']))
            into = [0] * len(out)
            for from_wave, source, target, _, n in flows:
                if from_wave == position + 1:
                    out[source] += n
                    into[target] += n
            self.assertEqual(numbers(wave['n']), out)
            self.assertEqual(numbers(following['n']), into)


class AttritionTests(Case):
    def test_the_classes_add_up_and_the_rate_is_at_the_chosen_wave(self) -> None:
        payload = load('attrition')
        self.assertEqual(CLASSES, payload['classes'])
        self.assertIsNone(payload['weighting'])
        baseline, at, size = number(payload['baseline_wave']), number(payload['at']), number(payload['size'])
        waves = {number(mapping(wave)['wave']): numbers(mapping(wave)['counts']) for wave in items(payload['waves'])}
        self.assertEqual(list(range(baseline + 1, 5)), list(waves))
        self.assertTrue(all(sum(counts) == size for counts in waves.values()))
        retained, attrited = waves[at][0], waves[at][1]
        self.assertAlmostEqual(real(payload['rate']), 100 * attrited / (retained + attrited))
        filters = mapping(payload['class_filters'])
        self.assertEqual(set(CLASSES), set(filters))
        self.assertEqual((None, None), (filters['no_evidence'], filters['unrecorded']))
        self.assertTrue(all(text(filters[cls]).endswith(f'@{at}') for cls in CLASSES[:4]))

    def test_each_comparison_splits_the_retained_and_the_attrited(self) -> None:
        payload = load('attrition')
        at = number(payload['at'])
        counts = next(
            numbers(mapping(wave)['counts']) for wave in items(payload['waves']) if mapping(wave)['wave'] == at
        )
        for comparison in map(mapping, items(payload['comparisons'])):
            with self.subTest(concept=comparison['concept']):
                rows = [mapping(row) for row in items(comparison['rows'])]
                missing = numbers(comparison['missing'])
                for row in rows:
                    retained, attrited = number(row['retained']), number(row['attrited'])
                    rate = row['rate']
                    if retained + attrited:
                        self.assertAlmostEqual(real(rate), 100 * attrited / (retained + attrited))
                    else:
                        self.assertIsNone(rate)
                if comparison['unit'] == 'people':
                    self.assertEqual(counts[0], sum(number(row['retained']) for row in rows) + missing[0])
                    self.assertEqual(counts[1], sum(number(row['attrited']) for row in rows) + missing[1])
                medians = comparison['medians']
                self.assertTrue(medians is None or len(items(medians)) == 2)


class QualityTests(Case):
    def test_counts_are_bounded_by_the_scope(self) -> None:
        payload = load('quality')
        flags = [mapping(flag) for flag in items(payload['flags'])]
        self.assertEqual(FLAG_KEYS, [flag['key'] for flag in flags])
        for flag in flags:
            self.assertLessEqual(number(flag['flagged']), number(flag['checked']))
            self.assertLessEqual(number(flag['checked']), number(payload['size']))

    def test_the_people_page_agrees_with_the_counts(self) -> None:
        page = load('quality_people')
        flagged = {mapping(flag)['key']: number(mapping(flag)['flagged']) for flag in items(load('quality')['flags'])}
        total = number(page['total'])
        self.assertEqual(flagged[text(page['key'])], total)
        self.assertEqual(math.ceil(total / 40), page['pages'])
        rows = [items(row) for row in items(page['people'])]
        self.assertEqual(min(40, total - 40 * (number(page['page']) - 1)), len(rows))
        pids = [number(row[0]) for row in rows]
        self.assertEqual(sorted(set(pids)), pids)
        for _, pairs in rows:
            for pair in map(numbers, items(pairs)):
                self.assertTrue(1 <= pair[0] < pair[1] <= 4)

    def test_timeline_flags_pair_observed_differing_cells(self) -> None:
        payload = load('timeline_flags')
        statuses = [mapping(wave)['status'] for wave in items(payload['waves'])]
        for flag in map(mapping, items(payload['flags'])):
            self.assertIn(flag['key'], FLAG_KEYS)
            cells = items(flag['cells'])
            self.assertEqual(4, len(cells))
            for first, second in map(numbers, items(flag['pairs'])):
                self.assertEqual(('observed', 'observed'), (statuses[first - 1], statuses[second - 1]))
                self.assertTrue(all(isinstance(cells[wave - 1], str | int | float) for wave in (first, second)))
                self.assertNotEqual(cells[first - 1], cells[second - 1])


if __name__ == '__main__':
    unittest.main()
