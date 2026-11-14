"""Weighted trajectories (docs/design/phase7.md §2.2, §2.4, P7-W2): the use case and domain with fake ports, the
synthetic weighted payload fixtures rebuilt from fake paths, and the DuckDB reader's weighted read on the real data."""

from collections import defaultdict
from collections.abc import Mapping
import itertools
import json
from pathlib import Path
from typing import ClassVar
import unittest

import duckdb

from explorer.composition import build_concepts, connect
from explorer.modules.concepts import Concept, Entity, Kind, MissingReason, Tally, ValuePlan, WeightKind, WeightPlan
from explorer.modules.concepts.domain.model import FrozenMap, Source, SurveyModule
from explorer.modules.trajectories import (
    DEATH_CONCEPT,
    DEATH_STATES,
    WAVES,
    Cohort,
    InvalidTrajectory,
    Observation,
    TrajectoriesFacade,
    Trajectory,
    TrajectoryPlan,
    WavePlan,
    WeightedPaths,
    Weighting,
    WeightsUnavailable,
)
from explorer.modules.trajectories.domain.states import state_space
from explorer.modules.trajectories.domain.trajectory import flows, matrix, trajectory
from explorer.persistence.duckdb.trajectories.reader import DuckDbTrajectoryReader
from tests.test_trajectories_application import (
    INCOME,
    OUTCOME,
    WORKED,
    FakePlans,
    FakeReader,
    UnusedCompare,
    income_observation,
)
from tests.user_concepts import temp_store_path

type Json = dict[str, 'Json'] | list['Json'] | str | int | float | bool | None
type Paths = dict[tuple[Observation, ...], int]
type Weighted = dict[tuple[Observation, ...], Tally]

FIXTURES = Path(__file__).parent / 'fixtures' / 'phase7'
# The synthetic fixtures give a path the weight n times a factor set by the person's wave-1 state (the first six states;
# states 6 and 7 have no one in wave 1).
FACTORS = (1520.5, 1610.2, 1745.8, 1890.1, 2105.6, 1580.0)
WEIGHTING = Weighting(WeightKind.CROSS_SECTIONAL, 'household_weight', 1, 15846, 1359, 26829793)


def load(name: str) -> dict[str, Json]:
    loaded = json.loads((FIXTURES / f'{name}.json').read_text(encoding='utf-8'))
    assert isinstance(loaded, dict)
    return loaded


def items(value: Json) -> list[Json]:
    assert isinstance(value, list)
    return value


def integer(value: Json) -> int:
    assert isinstance(value, int)
    return value


def real(value: Json) -> float:
    assert isinstance(value, int | float)
    return float(value)


def weight_plan(kind: WeightKind, wave: int) -> WeightPlan:
    cross = kind is WeightKind.CROSS_SECTIONAL
    concept = 'household_weight' if cross else 'panel_weight'
    value = ValuePlan(concept, wave, Entity.HOUSEHOLD if cross else Entity.PERSON, Kind.NUMBER, (), None, None)
    return WeightPlan(kind, wave, value, cross)


class WeightedPlans(FakePlans):
    def __init__(self, *concepts: Concept) -> None:
        super().__init__(*concepts)
        self.weight_calls: list[tuple[WeightKind, int]] = []

    def weight_plan(self, kind: WeightKind, wave: int) -> WeightPlan:
        self.weight_calls.append((kind, wave))
        return weight_plan(kind, wave)


class WeightedReader(FakeReader):
    def __init__(self, paths: Paths, weighted: Weighted, uncovered: int = 0) -> None:
        super().__init__(paths)
        self._weighted = weighted
        self._uncovered = uncovered
        self.weighted_calls: list[tuple[TrajectoryPlan, Cohort, WeightPlan]] = []

    def weighted_paths(self, plan: TrajectoryPlan, cohort: Cohort, weight: WeightPlan) -> WeightedPaths:
        self.weighted_calls.append((plan, cohort, weight))
        return WeightedPaths(self._weighted, self._uncovered)


def facade(reader: FakeReader, plans: WeightedPlans) -> TrajectoriesFacade:
    return TrajectoriesFacade.from_ports(reader=reader, concepts=plans, compare=UnusedCompare())


def glue(paths: Mapping[tuple[int, ...], int], flows_: Mapping[int, tuple[int, int]]) -> dict[tuple[int, ...], int]:
    """Extends paths by one wave. `flows_` maps `source * 10 + target` to the people moving that way. Where the paths
    and the flows meet at a state, the incoming paths (in path order) and the outgoing targets (in state order) are
    paired by a northwest-corner coupling, so every adjacent-wave count stays exact."""
    glued: dict[tuple[int, ...], int] = {}
    by_state: dict[int, list[tuple[tuple[int, ...], int]]] = defaultdict(list)
    for path, count in paths.items():
        by_state[path[-1]].append((path, count))
    for state, incoming in by_state.items():
        outgoing = sorted((key % 10, people) for key, (_, people) in flows_.items() if key // 10 == state and people)
        assert sum(count for _, count in incoming) == sum(people for _, people in outgoing)
        queue = sorted(incoming)
        out = list(outgoing)
        i = j = 0
        left, wanted = queue[0][1], out[0][1]
        while i < len(queue) and j < len(out):
            moved = min(left, wanted)
            path = (*queue[i][0], out[j][0])
            glued[path] = glued.get(path, 0) + moved
            left, wanted = left - moved, wanted - moved
            if not left:
                i += 1
                left = queue[i][1] if i < len(queue) else 0
            if not wanted:
                j += 1
                wanted = out[j][1] if j < len(out) else 0
    return glued


class FixtureTests(unittest.TestCase):
    """trajectories_matrix_weighted.json and trajectories_sankey_weighted.json from fake four-wave paths.

    Both fixtures are synthetic. Their `n` come out exactly. The weights of wave 1, of the 1→2 flows and matrix and of
    wave 2's counts follow from the wave-1 factors, so they match the fixture within rounding. A path's weight in later
    waves depends on how the people of adjacent flows are paired, which the fixture's own pairing doesn't reveal: the
    2→3 and 3→4 flows and the wave 3 and 4 counts are therefore checked against sums over these paths.
    """

    def setUp(self) -> None:
        self.sankey = load('trajectories_sankey_weighted')
        self.matrix_payload = load('trajectories_matrix_weighted')
        by_wave: dict[int, dict[int, tuple[int, int]]] = defaultdict(dict)
        for wave, source, target, count, people in (items(flow) for flow in items(self.sankey['flows'])):
            by_wave[integer(wave)][integer(source) * 10 + integer(target)] = (integer(count), integer(people))
        first = {key: people for key, (_, people) in by_wave[1].items() if people}
        paths = {(key // 10, key % 10): people for key, people in first.items()}
        self.state_paths = glue(glue(paths, by_wave[2]), by_wave[3])
        self.weighted: Weighted = {
            tuple(income_observation(state) for state in path): Tally(people, people * FACTORS[path[0]])
            for path, people in self.state_paths.items()
        }
        # The 1,359 people without a weight sit in the unweighted paths only.
        self.everyone: Paths = {observations: tally.n for observations, tally in self.weighted.items()}
        self.everyone[(income_observation(0),) * len(WAVES)] += 1359
        self.plans = WeightedPlans(OUTCOME, INCOME)
        self.reader = WeightedReader(self.everyone, self.weighted, 1359)
        self.trajectories = facade(self.reader, self.plans)
        self.built = self.trajectories.trajectory('household_income', Cohort(1, None), None, WeightKind.CROSS_SECTIONAL)

    def path_sum(self, wave: int, state: int) -> float:
        position = WAVES.index(wave)
        return sum(people * FACTORS[path[0]] for path, people in self.state_paths.items() if path[position] == state)

    def flow_sum(self, wave: int, source: int, target: int) -> float:
        position = WAVES.index(wave)
        return sum(
            people * FACTORS[path[0]]
            for path, people in self.state_paths.items()
            if path[position] == source and path[position + 1] == target
        )

    def test_the_weighting_is_the_fixtures(self) -> None:
        self.assertEqual(WEIGHTING, self.built.weighting)
        for payload in (self.sankey, self.matrix_payload):
            self.assertEqual((payload['size'], payload['n']), (WEIGHTING.population, WEIGHTING.covered))
        self.assertEqual(self.plans.weight_calls, [(WeightKind.CROSS_SECTIONAL, 1)])
        self.assertEqual(sum(self.everyone.values()), self.built.size)  # the dots keep everyone

    def test_wave_counts(self) -> None:
        for wave, counts in zip(self.built.waves, items(self.sankey['waves']), strict=True):
            assert isinstance(counts, dict)
            self.assertEqual(wave.wave, counts['wave'])
            self.assertEqual(counts['n'], list(wave.n or ()), f'wave {wave.wave} n')
            for state, (found, expected) in enumerate(zip(wave.counts, items(counts['counts']), strict=True)):
                reference = real(expected) if wave.wave <= 2 else self.path_sum(wave.wave, state)
                self.assertLessEqual(abs(found - reference), 1, f'wave {wave.wave} state {state}')
            self.assertEqual(sum(wave.missing.values()), wave.counts[5])
            self.assertEqual(sum((wave.missing_n or {}).values()), (wave.n or ())[5])

    def test_matrix(self) -> None:
        expected = self.matrix_payload['matrix']
        assert isinstance(expected, dict)
        found = matrix(self.built, integer(expected['from']), integer(expected['to']))
        self.assertEqual(expected['n'], [list(row) for row in found.n or ()])
        for row, wanted, percents, shares in zip(
            found.counts, items(expected['counts']), found.row_percent, items(expected['row_percent']), strict=True
        ):
            for found_count, wanted_count in zip(row, items(wanted), strict=True):
                self.assertLessEqual(abs(found_count - real(wanted_count)), 1)
            for percent, share in zip(percents, items(shares), strict=True):
                if share is None:
                    self.assertIsNone(percent)
                else:
                    assert percent is not None
                    self.assertAlmostEqual(percent, real(share), delta=1e-3)

    def test_flows(self) -> None:
        found = {(flow.from_wave, flow.source, flow.target): flow for flow in flows(self.built)}
        expected = [items(flow) for flow in items(self.sankey['flows'])]
        self.assertEqual(len(expected), len(found))
        worst = 0.0
        for wave, source, target, count, people in expected:
            flow = found[integer(wave), integer(source), integer(target)]
            self.assertEqual(integer(people), flow.n)
            reference = real(count) if wave == 1 else self.flow_sum(integer(wave), integer(source), integer(target))
            self.assertLessEqual(abs(flow.count - reference), 1, f'flow {wave}:{source}→{target}')
            worst = max(worst, abs(flow.count - real(count)))
        self.assertGreater(worst, 0)  # the fixture's later flows do differ from these paths' sums

    def test_matrix_and_flows_add_up_to_the_wave_counts(self) -> None:
        cells = len(self.built.space.states)
        for first, second in itertools.pairwise(WAVES):
            grid = matrix(self.built, first, second)
            for state, row in enumerate(grid.counts):
                self.assertLessEqual(abs(sum(row) - self.built.waves[first - 1].counts[state]), cells)
            outgoing: dict[int, int] = defaultdict(int)
            for flow in flows(self.built):
                if flow.from_wave == first:
                    outgoing[flow.source] += flow.count
            for state, count in outgoing.items():
                self.assertLessEqual(abs(count - self.built.waves[first - 1].counts[state]), cells)

    def test_the_state_space_and_dots_are_those_of_the_unweighted_trajectory(self) -> None:
        unweighted = facade(FakeReader(self.everyone), self.plans).trajectory('household_income', Cohort(1, None), None)
        self.assertEqual(unweighted.space, self.built.space)
        self.assertEqual(unweighted.paths, self.built.paths)
        self.assertEqual((unweighted.size, unweighted.binning), (self.built.size, self.built.binning))
        self.assertEqual(
            ([None] * 4, None, None), ([w.n for w in unweighted.waves], unweighted.tallies, unweighted.weighting)
        )


def small() -> tuple[Paths, Weighted]:
    yes, no = (Observation(True, False, state=key) for key in ('1', '2'))
    paths: Paths = {(yes, yes, no, no): 3, (no, no, no, no): 1}
    weighted: Weighted = {(yes, yes, no, no): Tally(2, 5.0), (no, no, no, no): Tally(1, 1.6)}
    return paths, weighted


class UseCaseTests(unittest.TestCase):
    def build(self) -> tuple[WeightedReader, WeightedPlans, TrajectoriesFacade]:
        paths, weighted = small()
        reader = WeightedReader(paths, weighted, 1)
        plans = WeightedPlans(OUTCOME, WORKED)
        return reader, plans, facade(reader, plans)

    def test_cross_sectional_reads_the_baseline_waves_weight_for_every_wave(self) -> None:
        for baseline in (1, 2, 3):
            reader, plans, trajectories = self.build()
            cohort = Cohort(baseline, None)
            trajectories.trajectory('adult.a_xyz', cohort, None, WeightKind.CROSS_SECTIONAL, end=2)
            self.assertEqual([(WeightKind.CROSS_SECTIONAL, baseline)], plans.weight_calls)
            (call,) = reader.weighted_calls
            self.assertEqual((cohort, weight_plan(WeightKind.CROSS_SECTIONAL, baseline)), call[1:])

    def test_panel_reads_the_end_waves_weight(self) -> None:
        for end, expected in ((None, 4), (2, 2), (3, 3), (4, 4)):
            reader, plans, trajectories = self.build()
            cohort = Cohort(1, None)
            if end is None:
                trajectories.trajectory('adult.a_xyz', cohort, None, WeightKind.PANEL)
            else:
                trajectories.trajectory('adult.a_xyz', cohort, None, WeightKind.PANEL, end=end)
            self.assertEqual([(WeightKind.PANEL, expected)], plans.weight_calls)
            self.assertEqual(weight_plan(WeightKind.PANEL, expected), reader.weighted_calls[0][2])

    def test_panel_needs_wave_one_and_an_end_wave_with_a_panel_weight(self) -> None:
        for baseline in (2, 3, 4):
            reader, plans, trajectories = self.build()
            with self.assertRaisesRegex(WeightsUnavailable, 'follow a cohort from wave 1'):
                trajectories.trajectory('adult.a_xyz', Cohort(baseline, None), None, WeightKind.PANEL)
            self.assertEqual(([], []), (plans.weight_calls, reader.weighted_calls))
        reader, plans, trajectories = self.build()
        for end in (1, 0, 5):
            with self.assertRaisesRegex(WeightsUnavailable, 'no panel weight'):
                trajectories.trajectory('adult.a_xyz', Cohort(1, None), None, WeightKind.PANEL, end=end)
        self.assertEqual(([], []), (plans.weight_calls, reader.weighted_calls))

    def test_a_weighted_trajectory_still_needs_a_baseline(self) -> None:
        _, _, trajectories = self.build()
        cohort = Cohort(None, frozenset({1}))
        with self.assertRaises(InvalidTrajectory):
            trajectories.trajectory('adult.a_xyz', cohort, None, WeightKind.CROSS_SECTIONAL)

    def test_weights_change_the_numbers_and_not_the_axis(self) -> None:
        _, _, trajectories = self.build()
        cohort = Cohort(1, None)
        plain = facade(FakeReader(small()[0]), WeightedPlans(OUTCOME, WORKED))
        unweighted = plain.trajectory('adult.a_xyz', cohort, None)
        weighted = trajectories.trajectory('adult.a_xyz', cohort, None, WeightKind.CROSS_SECTIONAL)
        self.assertEqual(unweighted.space, weighted.space)
        self.assertEqual((unweighted.paths, unweighted.size), (weighted.paths, weighted.size))
        self.assertNotEqual(unweighted.waves[0].counts, weighted.waves[0].counts)
        self.assertEqual(Weighting(WeightKind.CROSS_SECTIONAL, 'household_weight', 1, 3, 1, 7), weighted.weighting)

    def test_unweighted_trajectory_carries_no_weights(self) -> None:
        reader, plans, trajectories = self.build()
        built = trajectories.trajectory('adult.a_xyz', Cohort(1, None), None)
        self.assertEqual(([], []), (plans.weight_calls, reader.weighted_calls))
        self.assertEqual((None, None), (built.tallies, built.weighting))
        self.assertEqual({None}, {wave.n for wave in built.waves} | {wave.missing_n for wave in built.waves})
        self.assertIsNone(matrix(built, 1, 2).n)
        self.assertEqual({None}, {flow.n for flow in flows(built)})


class DomainTests(unittest.TestCase):
    def setUp(self) -> None:
        self.yes, self.no = (Observation(True, False, state=key) for key in ('1', '2'))
        self.miss = Observation(True, False, missing=MissingReason.MISSING_CODE)
        self.none = Observation(True, False, missing=MissingReason.NO_RECORD)
        self.space = state_space(WORKED, {}, None, {(self.yes, self.no, self.miss, self.none): 1})

    def fold(self, weighted: Weighted) -> Trajectory:
        counts = {key: tally.n for key, tally in weighted.items()}
        weighting = Weighting.of(WeightKind.CROSS_SECTIONAL, 'household_weight', 1, weighted.values(), 0)
        return trajectory('adult.a_xyz', None, Cohort(1, None), self.space, counts, weighted, weighting)

    def test_unit_weights_give_the_integer_trajectory(self) -> None:
        yes, no, miss = self.yes, self.no, self.miss
        counts: Paths = {(yes, yes, no, miss): 4, (yes, no, no, no): 2, (no, miss, miss, yes): 3, (no, no, yes, yes): 1}
        unweighted = trajectory('adult.a_xyz', None, Cohort(1, None), self.space, counts)
        unit = self.fold({key: Tally(count, float(count)) for key, count in counts.items()})
        self.assertEqual([wave.counts for wave in unweighted.waves], [wave.counts for wave in unit.waves])
        self.assertEqual([wave.missing for wave in unweighted.waves], [wave.missing for wave in unit.waves])
        self.assertEqual([wave.counts for wave in unit.waves], [wave.n for wave in unit.waves])
        for first, second in ((1, 2), (1, 4), (2, 3)):
            plain, unit_matrix = matrix(unweighted, first, second), matrix(unit, first, second)
            self.assertEqual(plain.counts, unit_matrix.counts)
            self.assertEqual(plain.counts, unit_matrix.n)
            self.assertEqual(plain.row_percent, unit_matrix.row_percent)
        self.assertEqual(
            [(f.from_wave, f.source, f.target, f.count) for f in flows(unweighted)],
            [(f.from_wave, f.source, f.target, f.count) for f in flows(unit)],
        )
        self.assertEqual([f.count for f in flows(unit)], [f.n for f in flows(unit)])

    def test_cells_are_rounded_once_from_unrounded_weights(self) -> None:
        yes, no = self.yes, self.no
        built = self.fold({(yes, yes, yes, yes): Tally(1, 0.4), (yes, no, no, no): Tally(1, 0.4)})
        self.assertEqual((1, 0, 0), (built.waves[0].counts[0], built.waves[1].counts[0], built.waves[1].counts[1]))
        grid = matrix(built, 1, 2)  # each cell holds 0.4, which rounds to 0
        self.assertEqual(((0, 0), (0, 0)), tuple(row[:2] for row in grid.counts[:2]))
        assert grid.n is not None
        self.assertEqual(((1, 1), (0, 0)), tuple(row[:2] for row in grid.n[:2]))
        self.assertEqual((50.0, 50.0), tuple(grid.row_percent[0][:2]))
        kept = {(f.from_wave, f.source, f.target): (f.count, f.n) for f in flows(built)}
        self.assertEqual((0, 1), kept[1, 0, 0])  # a flow of people whose weights round to zero stays, with its n

    def test_missing_is_weighted_with_the_people_behind_it(self) -> None:
        yes, miss, none = self.yes, self.miss, self.none
        built = self.fold(
            {
                (yes, miss, miss, none): Tally(2, 10.2),
                (yes, none, miss, none): Tally(1, 4.4),
                (yes, yes, yes, yes): Tally(3, 6.0),
            }
        )
        second = built.waves[1]
        self.assertEqual({MissingReason.MISSING_CODE: 10, MissingReason.NO_RECORD: 4}, dict(second.missing))
        self.assertEqual({MissingReason.MISSING_CODE: 2, MissingReason.NO_RECORD: 1}, dict(second.missing_n or {}))
        assert built.tallies is not None
        folded = built.tallies[(0, 2, 2, 2)]
        self.assertEqual(3, folded.n)
        self.assertAlmostEqual(14.6, folded.weight)

    def test_both_the_weighted_paths_and_the_weighting_or_neither(self) -> None:
        paths: Paths = {(self.yes,) * 4: 1}
        with self.assertRaises(ValueError):
            trajectory('adult.a_xyz', None, Cohort(1, None), self.space, paths, {(self.yes,) * 4: Tally(1, 1.0)})
        with self.assertRaises(ValueError):
            trajectory('adult.a_xyz', None, Cohort(1, None), self.space, paths, None, WEIGHTING)

    def test_weighting_sums_the_covered(self) -> None:
        found = Weighting.of(WeightKind.PANEL, 'panel_weight', 4, [Tally(2, 10.4), Tally(3, 5.4)], 7)
        self.assertEqual(Weighting(WeightKind.PANEL, 'panel_weight', 4, 5, 7, 16), found)


def src(module: SurveyModule, column: str) -> Source:
    return Source(module, column, 'weight', frozenset(), FrozenMap(), FrozenMap())


def household_weight(wave: int) -> WeightPlan:
    """A hand-built `household_derived.wgt` plan for the cross-sectional weight (the curated concept is W1's)."""
    value = ValuePlan(
        'household_weight',
        wave,
        Entity.HOUSEHOLD,
        Kind.NUMBER,
        (src(SurveyModule.HOUSEHOLD_DERIVED, 'wgt'),),
        None,
        None,
    )
    return WeightPlan(WeightKind.CROSS_SECTIONAL, wave, value, True)


def panel_weight(wave: int) -> WeightPlan:
    value = ValuePlan(
        'panel_weight', wave, Entity.PERSON, Kind.NUMBER, (src(SurveyModule.INDIVIDUAL_DERIVED, 'pweight'),), None, None
    )
    return WeightPlan(WeightKind.PANEL, wave, value, False)


class ReaderTests(unittest.TestCase):
    """The weighted read against the real nids.duckdb (docs/design/phase7.md §2.1, §2.7)."""

    connection: ClassVar[duckdb.DuckDBPyConnection]
    reader: ClassVar[DuckDbTrajectoryReader]
    plan: ClassVar[TrajectoryPlan]

    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        concepts = build_concepts(cls.connection, temp_store_path())
        cls.reader = DuckDbTrajectoryReader(cls.connection)
        waves = tuple(
            WavePlan(wave, concepts.plan('employment_status', wave), concepts.plan(DEATH_CONCEPT, wave), None)
            for wave in WAVES
        )
        cls.plan = TrajectoryPlan('employment_status', waves, DEATH_STATES)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def totals(self, found: WeightedPaths) -> tuple[int, float]:
        return sum(tally.n for tally in found.paths.values()), sum(tally.weight for tally in found.paths.values())

    def test_wave_one_household_weight_covers_residents_of_weighted_households(self) -> None:
        found = self.reader.weighted_paths(self.plan, Cohort(1, None), household_weight(1))
        covered, weight = self.totals(found)
        self.assertEqual((28226, 2915), (covered, found.uncovered))
        self.assertEqual(31141, sum(self.reader.paths(self.plan, Cohort(1, None)).values()))
        self.assertAlmostEqual(weight, 49296223, delta=1)  # the South African population of 2008, ≈ 49.3 million
        self.assertEqual(sum(self.reader.paths(self.plan, Cohort(1, None)).values()), covered + found.uncovered)

    def test_the_weight_is_the_one_each_person_carries_in_the_baseline_wave(self) -> None:
        found = self.reader.weighted_paths(self.plan, Cohort(2, None), household_weight(2))
        covered, weight = self.totals(found)
        self.assertEqual((29373, 5843), (covered, found.uncovered))
        self.assertAlmostEqual(weight, 50771827, delta=1)

    def test_non_residents_of_weighted_households_are_uncovered_only_when_resident_only(self) -> None:
        everyone = household_weight(2)
        open_ended = WeightPlan(everyone.kind, everyone.wave, everyone.value, False)
        found = self.reader.weighted_paths(self.plan, Cohort(2, None), open_ended)
        self.assertEqual((29373 + 718, 5843 - 718), (self.totals(found)[0], found.uncovered))

    def test_panel_weight_covers_the_people_interviewed_in_the_end_wave(self) -> None:
        wave_four = self.reader.weighted_paths(self.plan, Cohort(4, None), panel_weight(4))
        self.assertEqual(23538, self.totals(wave_four)[0])
        self.assertAlmostEqual(self.totals(wave_four)[1] / 1e6, 48.5, delta=0.05)
        from_wave_one = self.reader.weighted_paths(self.plan, Cohort(1, None), panel_weight(4))
        self.assertEqual((21702, 9439), (self.totals(from_wave_one)[0], from_wave_one.uncovered))
        self.assertEqual(
            (0, 31141), (self.totals(self.reader.weighted_paths(self.plan, Cohort(1, None), panel_weight(1)))[0], 31141)
        )

    def test_a_cohort_of_people_is_read_for_those_people_only(self) -> None:
        rows = self.connection.execute(
            'SELECT p.pid, p.is_resident AND h.wgt > 0, h.wgt FROM person_wave p '
            'LEFT JOIN household_wave h ON h.hhid = p.hhid AND h.wave = p.wave '
            'WHERE p.wave = 1 ORDER BY p.pid LIMIT 400 OFFSET 5000'
        ).fetchall()
        cohort = Cohort(1, frozenset(int(row[0]) for row in rows))
        found = self.reader.weighted_paths(self.plan, cohort, household_weight(1))
        covered = [row for row in rows if row[1]]
        self.assertEqual((len(covered), len(rows) - len(covered)), (self.totals(found)[0], found.uncovered))
        self.assertAlmostEqual(self.totals(found)[1], sum(row[2] for row in covered), delta=1e-3)

    def test_each_weighted_path_is_part_of_an_unweighted_path(self) -> None:
        cohort = Cohort(1, None)
        paths = self.reader.paths(self.plan, cohort)
        found = self.reader.weighted_paths(self.plan, cohort, household_weight(1))
        for observations, tally in found.paths.items():
            self.assertLessEqual(tally.n, paths[observations])
            self.assertGreater(tally.weight, 0)

    def test_reads_are_cached_per_plan_cohort_and_weight(self) -> None:
        reader = DuckDbTrajectoryReader(self.connection)
        cohort = Cohort(1, None)
        first = reader.weighted_paths(self.plan, cohort, household_weight(1))
        self.assertIs(first, reader.weighted_paths(self.plan, cohort, household_weight(1)))
        other = reader.weighted_paths(self.plan, cohort, household_weight(2))
        self.assertIsNot(first, other)
        self.assertNotEqual(self.totals(first), self.totals(other))
        self.assertIsNot(first, reader.weighted_paths(self.plan, Cohort(2, None), household_weight(1)))
        self.assertIsNot(first, reader.weighted_paths(self.plan, cohort, panel_weight(4)))


if __name__ == '__main__':
    unittest.main()
