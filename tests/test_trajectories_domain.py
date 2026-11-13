"""Trajectory domain: precedence, binning, state spaces, folding, aggregates and the person timeline (phase3.md §8)."""

from collections.abc import Mapping
import itertools
import unittest

from explorer.modules.concepts import Binding, Concept, Entity, Kind, MissingReason, State
from explorer.modules.trajectories import (
    WAVES,
    Binning,
    Cohort,
    InvalidTrajectory,
    Observation,
    StateKind,
    StateSpace,
    Trajectory,
    WaveCondition,
)
from explorer.modules.trajectories.domain.binning import bin_edges, default_binning, quantile_edges
from explorer.modules.trajectories.domain.states import classify, state_space
from explorer.modules.trajectories.domain.timeline import person_timeline, timeline_keys
from explorer.modules.trajectories.domain.trajectory import flows, matrix, trajectory

type Paths = dict[tuple[Observation, ...], int]


def category(count: int) -> Concept:
    states = tuple(State(f's{index}', f'State {index}') for index in range(count))
    return Concept('cat', 'Category', Entity.PERSON, Kind.CATEGORY, '', '', states, (Binding(WAVES, (), None, None),))


def number(buckets: tuple[float, ...] = (), kind: Kind = Kind.MONEY) -> Concept:
    return Concept(
        'income', 'Income', Entity.HOUSEHOLD, kind, '', '', (), (Binding(WAVES, (), None, None),), buckets=buckets
    )


def seen(state: str | None = None, bin_: int | None = None) -> Observation:
    return Observation(True, False, state=state, bin=bin_)


MISSING = Observation(True, False, missing=MissingReason.MISSING_CODE)
NO_RECORD = Observation(True, False, missing=MissingReason.NO_RECORD)
DEAD = Observation(True, True, missing=MissingReason.NO_RECORD)
ABSENT = Observation(False, False, missing=MissingReason.NO_RECORD)


def same(observation: Observation) -> tuple[Observation, ...]:
    return (observation,) * len(WAVES)


def keys(space: StateSpace) -> list[str]:
    return [state.key for state in space.states]


class ClassifyTests(unittest.TestCase):
    """First match wins: no evidence, deceased, missing, else the value state."""

    def setUp(self) -> None:
        self.space = state_space(category(2), {}, None, {same(seen('s0')): 1, same(seen('s1')): 1})

    def test_every_evidence_deceased_reading_combination(self) -> None:
        readings: list[dict[str, str | MissingReason]] = [
            {'state': 's1'},
            {'missing': MissingReason.MISSING_CODE},
            {'missing': MissingReason.NOT_COLLECTED},
        ]
        names = keys(self.space)
        for evidence, deceased, reading in itertools.product((True, False), (True, False), readings):
            observation = Observation(
                evidence,
                deceased,
                state=str(reading['state']) if 'state' in reading else None,
                missing=MissingReason(reading['missing']) if 'missing' in reading else None,
            )
            expected = (
                '*no_evidence'
                if not evidence
                else '*deceased'
                if deceased
                else '*missing'
                if 'missing' in reading
                else 's1'
            )
            self.assertEqual(expected, names[classify(self.space, observation)], observation)

    def test_an_unknown_reading_is_an_error(self) -> None:
        with self.assertRaises(ValueError):
            classify(self.space, seen('s9'))


class QuantileEdgeTests(unittest.TestCase):
    def test_ten_distinct_values_give_five_equal_groups(self) -> None:
        self.assertEqual((1, 3, 5, 7, 9), quantile_edges({float(value): 1 for value in range(1, 11)}))

    def test_ties_repeat_edges(self) -> None:
        # 60% hold 1: the 20th and 40th percentiles are both 1, so edges 1 and 2 are both the next value up.
        self.assertEqual((1, 2, 2, 2, 3), quantile_edges({1.0: 6, 2.0: 2, 3.0: 2}))

    def test_a_single_value_gives_one_edge(self) -> None:
        self.assertEqual((4,), quantile_edges({4.0: 10}))

    def test_no_values_give_no_edges(self) -> None:
        self.assertEqual((), quantile_edges({}))
        self.assertEqual((), quantile_edges({3.0: 0}))


class BinEdgeTests(unittest.TestCase):
    def test_default_binning(self) -> None:
        self.assertIsNone(default_binning(category(3)))
        self.assertIs(Binning.FIXED, default_binning(number((0, 10))))
        self.assertIs(Binning.BASELINE, default_binning(number()))

    def test_fixed_uses_the_buckets_in_every_wave(self) -> None:
        self.assertEqual(dict.fromkeys(WAVES, (0, 10)), bin_edges(number((0, 10)), Binning.FIXED, {}, 1))

    def test_fixed_without_buckets_or_with_more_than_seven_edges_is_rejected(self) -> None:
        with self.assertRaisesRegex(InvalidTrajectory, 'baseline or wave'):
            bin_edges(number(), Binning.FIXED, {}, 1)
        with self.assertRaises(InvalidTrajectory):
            bin_edges(number(tuple(float(edge) for edge in range(8))), Binning.FIXED, {}, 1)
        self.assertEqual(7, len(bin_edges(number(tuple(float(e) for e in range(7))), Binning.FIXED, {}, 1)[1]))

    def test_a_category_cannot_be_binned(self) -> None:
        with self.assertRaises(InvalidTrajectory):
            bin_edges(category(2), Binning.WAVE, {}, 1)

    def test_baseline_uses_the_deduplicated_baseline_edges_in_every_wave(self) -> None:
        values = {2: {1.0: 6, 2.0: 2, 3.0: 2}, 3: {100.0: 1}}
        self.assertEqual(dict.fromkeys(WAVES, (1, 2, 3)), bin_edges(number(), Binning.BASELINE, values, 2))

    def test_baseline_without_baseline_values_is_rejected(self) -> None:
        with self.assertRaises(InvalidTrajectory):
            bin_edges(number(), Binning.BASELINE, {2: {5.0: 1}}, 1)

    def test_wave_gives_each_wave_its_own_edges(self) -> None:
        values = {1: {float(v): 1 for v in range(1, 11)}, 2: {1.0: 6, 2.0: 2, 3.0: 2}}
        edges = bin_edges(number(), Binning.WAVE, values, 1)
        self.assertEqual({1: (1, 3, 5, 7, 9), 2: (1, 2, 2, 2, 3), 3: (), 4: ()}, edges)


class BinnedStateSpaceTests(unittest.TestCase):
    def test_fixed_bins_drop_the_empty_open_bin_below_and_label_ranges(self) -> None:
        edges = dict.fromkeys(WAVES, (0.0, 2000.0, 5000.0))
        space = state_space(
            number((0, 2000, 5000)), edges, Binning.FIXED, {same(seen(bin_=1)): 2, same(seen(bin_=3)): 1}
        )
        self.assertEqual(['0..<2000', '5000..', '*missing', '*deceased', '*no_evidence'], keys(space))
        self.assertEqual(['R0–<2,000', 'R5,000+'], [state.label for state in space.states[:2]])
        self.assertEqual(((0, 2000),) * 4, space.states[0].bounds)
        self.assertEqual(((5000, None),) * 4, space.states[1].bounds)

    def test_values_below_the_baseline_minimum_fall_in_the_open_bin(self) -> None:
        edges = dict.fromkeys(WAVES, (10.0, 20.0))
        paths = {(seen(bin_=1), seen(bin_=0), seen(bin_=2), seen(bin_=2)): 3}
        space = state_space(number(), edges, Binning.BASELINE, paths)
        self.assertEqual(['..<10', '10..<20', '20..'], keys(space)[:3])
        self.assertEqual(0, space.index(seen(bin_=0)))
        self.assertEqual('<R10', space.states[0].label)

    def test_whole_number_labels(self) -> None:
        edges = dict.fromkeys(WAVES, (0.0, 15.0, 65.0))
        paths = {same(seen(bin_=index)): 1 for index in (1, 2, 3)}
        space = state_space(number((0, 15, 65), Kind.NUMBER), edges, Binning.FIXED, paths)
        self.assertEqual(['0–14', '15–64', '65+'], [state.label for state in space.states[:3]])

    def test_wave_quintiles_keep_five_groups_with_empty_ones_unbounded(self) -> None:
        edges = {1: (1.0, 3.0, 5.0, 7.0, 9.0), 2: (1.0, 2.0, 2.0, 2.0, 3.0), 3: (4.0,), 4: ()}
        space = state_space(number(), edges, Binning.WAVE, {same(seen(bin_=1)): 1})
        self.assertEqual(['q1', 'q2', 'q3', 'q4', 'q5'], keys(space)[:5])
        self.assertEqual('Quintile 1 (lowest)', space.states[0].label)
        self.assertEqual('Quintile 5 (highest)', space.states[4].label)
        self.assertEqual(((1, 3), (1, 2), (4, None), None), space.states[0].bounds)
        self.assertEqual(((3, 5), None, None, None), space.states[1].bounds)
        self.assertEqual(((9, None), (3, None), None, None), space.states[4].bounds)

    def test_numbers_never_fold(self) -> None:
        edges = dict.fromkeys(WAVES, tuple(float(edge) for edge in range(7)))
        paths = {same(seen(bin_=index)): 1 for index in range(8)}
        space = state_space(number(), edges, Binning.BASELINE, paths)
        self.assertEqual(8, sum(state.kind is StateKind.VALUE for state in space.states))


class CategoryStateSpaceTests(unittest.TestCase):
    def test_eight_held_states_do_not_fold_and_empty_states_are_dropped(self) -> None:
        paths = {same(seen(f's{index}')): 1 for index in range(9) if index != 4}
        space = state_space(category(9), {}, None, paths)
        self.assertEqual([f's{index}' for index in range(9) if index != 4], keys(space)[:8])
        self.assertEqual(['*missing', '*deceased', '*no_evidence'], keys(space)[8:])

    def test_nine_states_keep_the_seven_most_frequent_and_fold_the_rest(self) -> None:
        paths = {same(seen(f's{index}')): 10 + index for index in range(9)}
        space = state_space(category(9), {}, None, paths)
        self.assertEqual(['s2', 's3', 's4', 's5', 's6', 's7', 's8', '*other'], keys(space)[:8])
        other = space.states[7]
        self.assertEqual((StateKind.OTHER, 'Other', ('s0', 's1')), (other.kind, other.label, other.members))
        self.assertEqual(7, space.index(seen('s0')))

    def test_frequency_ties_keep_concept_order(self) -> None:
        paths = {same(seen(f's{index}')): 5 for index in range(25)}
        space = state_space(category(25), {}, None, paths)
        self.assertEqual([f's{index}' for index in range(7)], keys(space)[:7])
        self.assertEqual(tuple(f's{index}' for index in range(7, 25)), space.states[7].members)

    def test_frequency_is_summed_over_the_four_waves_and_ignores_dead_and_missing(self) -> None:
        paths: Paths = {same(seen(f's{index}')): 10 for index in range(2, 9)}
        paths[(seen('s0'), seen('s0'), DEAD, DEAD)] = 6  # 12 observations of s0
        paths[(seen('s1'), MISSING, ABSENT, ABSENT)] = 100  # 100 of s1
        paths[(DEAD, DEAD, DEAD, DEAD)] = 1000
        space = state_space(category(9), {}, None, paths)
        self.assertEqual(('s0', 's8'), space.states[7].members)  # s2–s8 tie at 40: concept order keeps s2–s7
        self.assertIn('s1', keys(space)[:7])


class ConditionTests(unittest.TestCase):
    def test_condition_round_trip_selects_exactly_its_state(self) -> None:
        observations = [
            *(seen(f's{index}') for index in range(10)),
            *(Observation(True, False, missing=reason) for reason in MissingReason),
            DEAD,
            Observation(True, True, state='s1'),
            ABSENT,
            Observation(False, True, state='s1'),
        ]
        paths = {same(seen(f's{index}')): 10 - index for index in range(10)}
        space = state_space(category(10), {}, None, paths)
        for wave, (index, state) in itertools.product(WAVES, enumerate(space.states)):
            condition = space.condition(wave, state.key)
            self.assertEqual(wave, condition.wave)
            for observation in observations:
                self.assertEqual(
                    index == space.index(observation), matches(condition, observation), (state, observation)
                )

    def test_bin_conditions_list_bin_indexes(self) -> None:
        space = state_space(number((0, 10)), dict.fromkeys(WAVES, (0.0, 10.0)), Binning.FIXED, {same(seen(bin_=2)): 1})
        self.assertEqual(frozenset({('bin', 2)}), space.condition(3, '10..').readings)

    def test_unknown_wave_or_key_is_rejected(self) -> None:
        space = state_space(category(2), {}, None, {same(seen('s0')): 1})
        with self.assertRaises(InvalidTrajectory):
            space.condition(5, 's0')
        with self.assertRaises(InvalidTrajectory):
            space.condition(1, 's1')  # dropped: nobody holds it


def matches(condition: WaveCondition, observation: Observation) -> bool:
    """A reference evaluation of a WaveCondition, as the adapter compiles it."""
    if condition.evidence is not None and observation.evidence != condition.evidence:
        return False
    if condition.deceased is not None and observation.deceased != condition.deceased:
        return False
    if condition.readings is None:
        return True
    held = {('state', observation.state), ('bin', observation.bin), ('missing', observation.missing)}
    return bool(held & condition.readings)


class AggregateTests(unittest.TestCase):
    def setUp(self) -> None:
        paths: Paths = {
            (seen('s0'), seen('s0'), seen('s1'), DEAD): 5,
            (seen('s0'), MISSING, seen('s1'), DEAD): 2,
            (seen('s1'), NO_RECORD, ABSENT, ABSENT): 3,
            (seen('s1'), MISSING, ABSENT, ABSENT): 1,
            (seen('s1'), seen('s1'), seen('s1'), seen('s0')): 4,
        }
        space = state_space(category(2), {}, None, paths)
        self.built = trajectory('cat', None, Cohort(1, None), space, paths)

    def test_wave_counts_sum_to_the_size_with_a_missing_breakdown(self) -> None:
        self.assertEqual(15, self.built.size)
        self.assertEqual([(7, 8, 0, 0, 0), (5, 4, 6, 0, 0), (0, 11, 0, 0, 4), (4, 0, 0, 7, 4)], counts(self.built))
        self.assertEqual({MissingReason.NO_RECORD: 3, MissingReason.MISSING_CODE: 3}, self.built.waves[1].missing)
        self.assertEqual({}, self.built.waves[0].missing)

    def test_raw_paths_fold_into_state_paths_largest_first(self) -> None:
        self.assertEqual({(0, 0, 1, 3): 5, (1, 1, 1, 0): 4, (1, 2, 4, 4): 4, (0, 2, 1, 3): 2}, dict(self.built.paths))
        self.assertEqual([5, 4, 4, 2], list(self.built.paths.values()))
        self.assertEqual([(1, 1, 1, 0), (1, 2, 4, 4)], list(self.built.paths)[1:3])

    def test_matrix_totals_are_the_wave_counts(self) -> None:
        for first, last in itertools.combinations(WAVES, 2):
            grid = matrix(self.built, first, last)
            self.assertEqual(counts(self.built)[first - 1], tuple(map(sum, grid.counts)))
            self.assertEqual(counts(self.built)[last - 1], tuple(map(sum, zip(*grid.counts, strict=True))))
        grid = matrix(self.built, 1, 2)
        self.assertEqual((100 * 5 / 7, 0.0, 100 * 2 / 7, 0.0, 0.0), grid.row_percent[0])
        self.assertEqual((None,) * 5, grid.row_percent[3])

    def test_matrix_waves_must_be_ordered_and_exist(self) -> None:
        for first, last in ((2, 2), (3, 1), (0, 2), (1, 5)):
            with self.assertRaises(InvalidTrajectory):
                matrix(self.built, first, last)

    def test_flows_conserve_the_wave_counts_and_omit_zeros(self) -> None:
        found = flows(self.built)
        self.assertTrue(all(flow.count for flow in found))
        for wave in WAVES[:-1]:
            out = [0] * 5
            into = [0] * 5
            for flow in found:
                if flow.from_wave == wave:
                    out[flow.source] += flow.count
                    into[flow.target] += flow.count
            self.assertEqual(counts(self.built)[wave - 1], tuple(out))
            self.assertEqual(counts(self.built)[wave], tuple(into))


def counts(built: Trajectory) -> list[tuple[int, ...]]:
    return [wave.counts for wave in built.waves]


class TimelineTests(unittest.TestCase):
    def test_timeline_keys_put_the_header_first_once(self) -> None:
        self.assertEqual(
            ('interview_outcome', 'age', 'income', 'cat'), timeline_keys(['income', 'age', 'cat', 'income'])
        )

    def test_cells_only_in_observed_waves_and_removed_rows(self) -> None:
        outcome = (seen('interviewed'), seen('interviewed'), DEAD, ABSENT)
        income = (Observation(True, False, value=3500), MISSING, DEAD, ABSENT)
        observations: Mapping[str, tuple[Observation, ...]] = {'interview_outcome': outcome, 'income': income}
        found = person_timeline(
            7, ('interview_outcome', 'income', 'gone'), (True, True, True, False), (11, 22, 33, None), observations
        )
        self.assertEqual(['observed', 'observed', 'deceased', 'no_evidence'], [wave.status for wave in found.waves])
        self.assertEqual([11, 22, 33, None], [wave.hhid for wave in found.waves])
        self.assertEqual((income[0], MISSING, None, None), found.rows[1].cells)
        self.assertIsNone(found.rows[2].cells)


if __name__ == '__main__':
    unittest.main()
