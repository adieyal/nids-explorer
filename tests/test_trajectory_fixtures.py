"""The phase 3 payload fixtures (docs/design/phase3.md §4.8) are complete and agree with each other.

Frontend PRs build against tests/fixtures/trajectories/*.json, so each file must be internally consistent and the
three trajectory views must describe the same cohort.
"""

from collections import Counter
import itertools
import json
import math
from pathlib import Path
from typing import ClassVar
import unittest

type Json = dict[str, 'Json'] | list['Json'] | str | int | float | bool | None
type Payload = dict[str, Json]

FIXTURES = Path(__file__).parent / 'fixtures' / 'trajectories'
PAGE_SIZE = 40
MISSING_REASONS = {'not_collected', 'no_record', 'missing_code', 'out_of_range', 'unmapped'}


def load(name: str) -> Payload:
    loaded: Json = json.loads((FIXTURES / f'{name}.json').read_text(encoding='utf-8'))
    assert isinstance(loaded, dict)
    return loaded


def mapping(value: Json) -> Payload:
    assert isinstance(value, dict)
    return value


def items(value: Json) -> list[Json]:
    assert isinstance(value, list)
    return value


def number(value: Json) -> int:
    assert isinstance(value, int) and not isinstance(value, bool)
    return value


def ints(value: Json) -> list[int]:
    return [number(item) for item in items(value)]


def matrix_of(value: Json) -> list[list[int]]:
    return [ints(row) for row in items(value)]


class TrajectoryViewFixtures(unittest.TestCase):
    """dots.json, matrix.json and sankey.json: one trajectory, three views."""

    def setUp(self) -> None:
        self.dots, self.matrix, self.sankey = load('dots'), load('matrix'), load('sankey')
        self.size = number(self.dots['size'])
        self.states = [mapping(state) for state in items(self.dots['states'])]
        self.counts = {number(mapping(w)['wave']): ints(mapping(w)['counts']) for w in items(self.dots['waves'])}

    def test_views_share_one_header(self) -> None:
        for other in (self.matrix, self.sankey):
            for key in ('concept', 'binning', 'baseline_wave', 'size', 'filters', 'warnings', 'states', 'waves'):
                self.assertEqual(self.dots[key], other[key], key)

    def test_each_view_sends_only_its_block(self) -> None:
        self.assertEqual({'dots'}, {'dots', 'matrix', 'flows'} & self.dots.keys())
        self.assertEqual({'matrix'}, {'dots', 'matrix', 'flows'} & self.matrix.keys())
        self.assertEqual({'flows'}, {'dots', 'matrix', 'flows'} & self.sankey.keys())

    def test_states_are_value_states_then_the_three_special_ones(self) -> None:
        kinds = [state['kind'] for state in self.states]
        self.assertEqual(['missing', 'deceased', 'no_evidence'], kinds[-3:])
        self.assertEqual({'value'}, set(kinds[:-3]))
        self.assertEqual(['*missing', '*deceased', '*no_evidence'], [state['key'] for state in self.states[-3:]])
        self.assertEqual(len(self.states), len({state['key'] for state in self.states}))
        for state in self.states[:-3]:
            self.assertEqual(4, len(items(state['bounds'])))
            self.assertIn('label', state)
        for state in self.states[-3:]:
            self.assertNotIn('label', state)
            self.assertNotIn('bounds', state)

    def test_wave_counts_sum_to_the_cohort_size(self) -> None:
        self.assertEqual([1, 2, 3, 4], sorted(self.counts))
        for wave, counts in self.counts.items():
            self.assertEqual(len(self.states), len(counts), wave)
            self.assertEqual(self.size, sum(counts), wave)

    def test_baseline_wave_has_evidence_for_everyone(self) -> None:
        self.assertEqual(0, self.counts[number(self.dots['baseline_wave'])][-1])

    def test_missing_breakdown_matches_the_missing_count(self) -> None:
        missing_index = next(i for i, state in enumerate(self.states) if state['kind'] == 'missing')
        for wave in items(self.dots['waves']):
            breakdown = {reason: number(count) for reason, count in mapping(mapping(wave)['missing']).items()}
            self.assertLessEqual(set(breakdown), MISSING_REASONS)
            self.assertNotIn(0, breakdown.values())
            self.assertEqual(self.counts[number(mapping(wave)['wave'])][missing_index], sum(breakdown.values()))

    def dot_paths(self) -> list[list[int]]:
        paths = [ints(path) for path in items(mapping(self.dots['dots'])['paths'])]
        for path in paths:
            self.assertEqual(5, len(path))
            for index in path[:4]:
                self.assertTrue(0 <= index < len(self.states), path)
            self.assertGreater(path[4], 0)
        return paths

    def test_dot_paths_are_distinct_largest_first_and_rebuild_the_counts(self) -> None:
        paths = self.dot_paths()
        self.assertEqual(len(paths), len({tuple(path[:4]) for path in paths}))
        self.assertEqual(sorted((path[4] for path in paths), reverse=True), [path[4] for path in paths])
        self.assertEqual(self.size, sum(path[4] for path in paths))
        for wave, counts in self.counts.items():
            rebuilt = Counter[int]()
            for path in paths:
                rebuilt[path[wave - 1]] += path[4]
            self.assertEqual(counts, [rebuilt[i] for i in range(len(self.states))], wave)

    def test_matrix_totals_are_the_wave_counts(self) -> None:
        block = mapping(self.matrix['matrix'])
        first, last = number(block['from']), number(block['to'])
        self.assertLess(first, last)
        counts = matrix_of(block['counts'])
        size = len(self.states)
        self.assertEqual([size] * size, [len(row) for row in counts])
        self.assertEqual(self.counts[first], [sum(row) for row in counts])
        self.assertEqual(self.counts[last], [sum(column) for column in zip(*counts, strict=True)])

    def test_matrix_row_percent_is_of_the_row_total(self) -> None:
        block = mapping(self.matrix['matrix'])
        counts = matrix_of(block['counts'])
        percents = items(block['row_percent'])
        self.assertEqual(len(counts), len(percents))
        for row, percent_row in zip(counts, percents, strict=True):
            cells = items(percent_row)
            self.assertEqual(len(row), len(cells))
            if sum(row) == 0:
                self.assertEqual([None] * len(row), cells)
                continue
            for count, cell in zip(row, cells, strict=True):
                assert isinstance(cell, int | float)
                self.assertAlmostEqual(100 * count / sum(row), cell, delta=0.005)

    def test_matrix_has_an_empty_row_where_nobody_is_in_a_state(self) -> None:
        block = mapping(self.matrix['matrix'])
        empty_rows = [i for i, row in enumerate(matrix_of(block['counts'])) if sum(row) == 0]
        self.assertTrue(empty_rows)
        self.assertEqual([None] * len(self.states), items(items(block['row_percent'])[empty_rows[0]]))

    def test_matrix_is_what_the_dot_paths_give(self) -> None:
        block = mapping(self.matrix['matrix'])
        first, last = number(block['from']), number(block['to'])
        size = len(self.states)
        built = [[0] * size for _ in range(size)]
        for path in self.dot_paths():
            built[path[first - 1]][path[last - 1]] += path[4]
        self.assertEqual(built, matrix_of(block['counts']))

    def test_flows_are_adjacent_ordered_nonzero_and_conserve_the_counts(self) -> None:
        flows = [ints(flow) for flow in items(self.sankey['flows'])]
        self.assertEqual(sorted(flows, key=lambda flow: flow[:3]), flows)
        self.assertNotIn(0, [flow[3] for flow in flows])
        self.assertEqual(len(flows), len({tuple(flow[:3]) for flow in flows}))
        for first in (1, 2, 3):
            pair = [flow for flow in flows if flow[0] == first]
            self.assertTrue(pair, first)
            for index in range(len(self.states)):
                self.assertEqual(self.counts[first][index], sum(f[3] for f in pair if f[1] == index), (first, index))
                self.assertEqual(
                    self.counts[first + 1][index], sum(f[3] for f in pair if f[2] == index), (first, index)
                )
        self.assertEqual({1, 2, 3}, {flow[0] for flow in flows})

    def test_flows_are_what_the_dot_paths_give(self) -> None:
        built = Counter[tuple[int, int, int]]()
        for path in self.dot_paths():
            for first in (1, 2, 3):
                built[first, path[first - 1], path[first]] += path[4]
        self.assertEqual(
            sorted([*key, count] for key, count in built.items()), [ints(f) for f in items(self.sankey['flows'])]
        )


class PeopleFixture(unittest.TestCase):
    """people.json is page 2 of the people with the first state in wave 1 and the second in wave 2."""

    selection: ClassVar[dict[int, int]] = {1: 0, 2: 1}

    def test_page_is_consistent_with_the_selection_and_the_dots(self) -> None:
        people, dots = load('people'), load('dots')
        paths = {tuple(ints(path)[:4]): ints(path)[4] for path in items(mapping(dots['dots'])['paths'])}
        states = len(items(dots['states']))
        selected = sum(n for path, n in paths.items() if all(path[w - 1] == s for w, s in self.selection.items()))
        total, page, pages = number(people['total']), number(people['page']), number(people['pages'])
        self.assertEqual(selected, total)
        self.assertEqual(math.ceil(total / PAGE_SIZE), pages)
        self.assertTrue(1 < page < pages or page == pages)
        rows = items(people['people'])
        self.assertEqual(PAGE_SIZE if page < pages else total - PAGE_SIZE * (pages - 1), len(rows))
        pids = [number(items(row)[0]) for row in rows]
        self.assertEqual(sorted(set(pids)), pids)
        for row in rows:
            path = ints(items(row)[1])
            self.assertEqual(4, len(path))
            self.assertTrue(all(0 <= index < states for index in path))
            self.assertIn(tuple(path), paths)
            for wave, state in self.selection.items():
                self.assertEqual(state, path[wave - 1])


class TimelineFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.timeline = load('timeline')
        self.waves = [mapping(wave) for wave in items(self.timeline['waves'])]
        self.rows = [mapping(row) for row in items(self.timeline['rows'])]

    def test_waves_are_in_order_with_a_household_only_when_observed(self) -> None:
        self.assertEqual([1, 2, 3, 4], [wave['wave'] for wave in self.waves])
        for wave in self.waves:
            self.assertIn(wave['status'], {'observed', 'deceased', 'no_evidence'})
            self.assertEqual(wave['status'] == 'observed', wave['hhid'] is not None)

    def test_header_rows_come_first_and_cells_are_null_where_not_observed(self) -> None:
        self.assertEqual(['interview_outcome', 'age'], [row['concept'] for row in self.rows[:2]])
        self.assertEqual(len({row['concept'] for row in self.rows}), len(self.rows))
        for row in self.rows:
            if row.get('removed') is True:
                self.assertNotIn('cells', row)
                continue
            cells = items(row['cells'])
            self.assertEqual(4, len(cells))
            for wave, cell in zip(self.waves, cells, strict=True):
                self.assertEqual(wave['status'] != 'observed', cell is None, row['concept'])

    def test_every_cell_kind_appears_and_missing_cells_name_a_reason(self) -> None:
        cells = [cell for row in self.rows if 'cells' in row for cell in items(row['cells']) if cell is not None]
        self.assertTrue(any(isinstance(cell, int | float) for cell in cells))
        self.assertTrue(any(isinstance(cell, str) for cell in cells))
        missing = [mapping(cell) for cell in cells if isinstance(cell, dict)]
        self.assertTrue(missing)
        for cell in missing:
            self.assertEqual({'missing'}, cell.keys())
            self.assertIn(cell['missing'], MISSING_REASONS)
        self.assertTrue(any(row.get('removed') is True for row in self.rows))

    def test_automatic_concepts_are_described_and_their_state_keys_resolve(self) -> None:
        concepts = mapping(self.timeline['concepts'])
        automatic = {str(row['concept']) for row in self.rows if '.' in str(row['concept'])}
        self.assertEqual(automatic, set(concepts))
        for key, description in concepts.items():
            described = mapping(description)
            state_keys = {mapping(state)['key'] for state in items(described['states'])}
            row = next(row for row in self.rows if row['concept'] == key)
            self.assertLessEqual({cell for cell in items(row['cells']) if isinstance(cell, str)}, state_keys)

    def test_detail_card_is_a_consistent_percentile_card(self) -> None:
        detail = mapping(self.timeline['detail'])
        card, indicator = mapping(detail['card']), mapping(detail['indicator'])
        check_numeric_card(self, card)
        self.assertEqual({'title', 'sources', 'measure', 'unit', 'minimum', 'maximum', 'note'}, indicator.keys())
        self.assertIn(card['indicator_id'], {row['concept'] for row in self.rows})


def check_numeric_card(test: unittest.TestCase, card: Payload) -> None:
    numeric = mapping(card['numeric'])
    count, below, equal, above = (number(numeric[key]) for key in ('count', 'below', 'equal', 'above'))
    test.assertEqual(count, below + equal + above)
    test.assertEqual(count, number(card['total']) - number(card['excluded']))
    percentile = numeric['percentile']
    assert isinstance(percentile, int | float)
    test.assertAlmostEqual(100 * (below + equal / 2) / count, percentile, places=6)


class HouseholdCardsFixture(unittest.TestCase):
    def test_cards_are_consistent_and_metadata_covers_automatic_concepts_only(self) -> None:
        payload = load('household_cards')
        cards = [mapping(card) for card in items(payload['cards'])]
        ids = [str(card['indicator_id']) for card in cards]
        self.assertEqual(len(ids), len(set(ids)))
        for card in cards:
            if card['numeric'] is not None:
                check_numeric_card(self, card)
                continue
            bars = [mapping(bar) for bar in items(card['categories'])]
            self.assertEqual(
                number(card['total']) - number(card['excluded']), sum(number(bar['count']) for bar in bars)
            )
            self.assertEqual(1, sum(1 for bar in bars if bar['current']))
            for bar in bars:
                percent = bar['percent']
                assert isinstance(percent, int | float)
                self.assertAlmostEqual(
                    100 * number(bar['count']) / (number(card['total']) - number(card['excluded'])), percent, places=6
                )
        indicators = mapping(payload['indicators'])
        self.assertEqual({card_id for card_id in ids if '.' in card_id}, set(indicators))
        for indicator in indicators.values():
            self.assertEqual(
                {'title', 'sources', 'measure', 'unit', 'minimum', 'maximum', 'note'}, mapping(indicator).keys()
            )


class FilmstripFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.payload = load('filmstrip')
        self.frames = [mapping(frame) for frame in items(self.payload['frames'])]
        tables = mapping(self.payload['family_tables'])
        self.nodes, self.links = items(tables['nodes']), items(tables['links'])
        self.readings = items(tables['readings'])
        self.layouts = [mapping(layout) for layout in items(self.payload['layouts'])]

    def test_frames_cover_the_four_waves_and_stop_where_the_main_line_stops(self) -> None:
        self.assertEqual([1, 2, 3, 4], [frame['wave'] for frame in self.frames])
        present = [frame for frame in self.frames if frame['hhid'] is not None]
        self.assertGreater(len(present), 1)
        self.assertLess(len(present), 4)
        self.assertEqual([frame['wave'] for frame in present], list(range(present[0]['wave'], present[-1]['wave'] + 1)))
        for frame in self.frames:
            if frame['hhid'] is None:
                self.assertEqual({'wave', 'hhid'}, frame.keys())
        self.assertEqual(1, sum(1 for frame in present if frame['shared'] is None))

    def test_frame_references_resolve_into_the_tables_and_layouts(self) -> None:
        for frame in (frame for frame in self.frames if frame['hhid'] is not None):
            family = mapping(frame['family'])
            node_ids, link_ids = ints(family['nodes']), ints(family['links'])
            pids = {number(mapping(self.nodes[i])['pid']) for i in node_ids}
            self.assertEqual(len(node_ids), len(pids))
            self.assertTrue(all(0 <= i < len(self.nodes) for i in node_ids))
            self.assertTrue(all(0 <= i < len(self.readings) for i in ints(family['readings'])))
            for i in link_ids:
                link = mapping(self.links[i])
                self.assertLessEqual({link['source'], link['target']}, pids)
                self.assertTrue(all(0 <= e < len(self.readings) for e in ints(link['evidence'])))
            layout = self.layouts[number(frame['layout'])]
            self.assertEqual(pids, {number(mapping(node)['pid']) for node in items(layout['nodes'])})
            self.assertEqual(
                sorted(
                    (mapping(self.links[i])['kind'], mapping(self.links[i])['source'], mapping(self.links[i])['target'])
                    for i in link_ids
                ),
                sorted(
                    (mapping(link)['kind'], mapping(link)['source'], mapping(link)['target'])
                    for link in items(layout['links'])
                ),
            )

    def test_shared_residents_do_not_exceed_either_household(self) -> None:
        present = [frame for frame in self.frames if frame['hhid'] is not None]
        sizes = {number(frame['wave']): len(items(mapping(frame['family'])['nodes'])) for frame in present}
        for previous, frame in itertools.pairwise(present):
            shared = previous['shared'] if frame['shared'] is None else frame['shared']
            self.assertLessEqual(number(shared), min(sizes[number(previous['wave'])], sizes[number(frame['wave'])]))

    def test_tables_are_deduplicated(self) -> None:
        for table in (self.nodes, self.links, self.readings):
            self.assertEqual(len(table), len({json.dumps(entry, sort_keys=True) for entry in table}))
        used_nodes = {i for frame in self.frames if 'family' in frame for i in ints(mapping(frame['family'])['nodes'])}
        self.assertEqual(set(range(len(self.nodes))), used_nodes)
