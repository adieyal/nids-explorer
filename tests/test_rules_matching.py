"""Contract: the DuckDB predicate compiler selects exactly the people the reference evaluator finds TRUE.

Temporal rules (quantifiers over waves, including gaps), first and last observed readings, comparisons with arithmetic
and functions, and rules that ground to a constant run against the evaluator on the same sample, ungrounded.

Predicates are generated deterministically over every node kind (AND, and nested trees of AND, OR and NOT), open,
inclusive and exclusive bounds, view and fixed waves (including a wave a concept does not collect), missing reasons, and
person and household concepts; the shared fixture's compound predicates run too. For a fixed sample of each view wave's
population, the evaluator is fed the same concept values the SQL reads: the concept relation from
`ConceptsFacade.values`, with household concepts read through the person's `person_wave` household.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
import json
from pathlib import Path
import random
import time
import unittest

from explorer.composition import build_concepts, build_rules, connect
from explorer.modules.concepts import ConceptValue, Entity, Kind, MissingReason
from explorer.modules.language import ground, readings
from explorer.modules.rules import (
    And,
    FixedWave,
    InRange,
    InStates,
    IsMissing,
    Missing,
    Not,
    Or,
    Predicate,
    RuleTimeout,
    Truth,
    Value,
    ViewWave,
    WaveRef,
)
from explorer.persistence.duckdb.rules.matching import DuckDbPeopleMatcher
from tests.user_concepts import temp_store_path

SEED = 20261113
COMPOUND_SEED = 20261114
PREDICATES_PER_WAVE = 45
COMPOUND_PREDICATES_PER_WAVE = 30
SAMPLE_EVERY = 37
CONCEPTS = (
    'gender',
    'employment_status',
    'marital_status',
    'interview_outcome',
    'electricity_access',
    'main_water_source',
    'age',
    'monthly_take_home_pay',
    'net_worth',
    'household_income',
    'household_residents',
)
REASONS = tuple(reason.value for reason in MissingReason)
TEMPORAL = (
    'exists waves a < b: marital_status@a in {married, living_with_partner} and marital_status@b = divorced_separated',
    'employment_status = employed in every wave',
    'employment_status = unemployed_strict in 2 consecutive waves',
    'exists waves a -> b: employment_status@a != employment_status@b',
    'every wave a: employment_status@a = employed or employment_status@a is missing(no_record)',
    'not (exists wave a: employment_status@a = unemployed_strict)',
    'exists wave view < a: marital_status@a = married',
    'every wave a <= view: gender@a = female',
    'gender = female or (every wave view < a: gender@a = female)',
    'exists wave a: household_income@a > 5000',
    'exists waves a, b: net_worth@a < 0 and net_worth@b > 0',
    'marital_status@first = never_married and marital_status@last = married',
    'marital_status@last != marital_status@first',
    'electricity_access@first is missing(no_record) or electricity_access@last = yes',
    'age@last - age@first >= 5',
    'household_income / household_residents >= 1000',
    'round(net_worth / 1000, 0) > 10',
    'round(monthly_take_home_pay / 7, 1) <= 300.5',
    'abs(age@1 - age@4) <= 6',
    'min(age, 30) = 30',
    'max(age@1, age@2) > 40',
    'age / (age - age) > 1',
    'monthly_take_home_pay * 12 >= household_income',
    'employment_status@1 = employment_status@view',
)
CASES = json.loads((Path(__file__).parent / 'fixtures' / 'filter_syntax_cases.json').read_text())

type Leaf = InStates | InRange | IsMissing


class Values(Mapping[tuple[str, int], Value]):
    """A person's values, read when the evaluator asks: a rule part that grounds to a constant reads values that
    `readings` leaves out, because the SQL never needs them."""

    def __init__(self, keys: set[tuple[str, int]], read: Callable[[str, int], Value]) -> None:
        self._keys = keys
        self._read = read

    def __getitem__(self, key: tuple[str, int]) -> Value:
        return self._read(*key)

    def __iter__(self) -> Iterator[tuple[str, int]]:
        return iter(self._keys)

    def __len__(self) -> int:
        return len(self._keys)


@dataclass(frozen=True)
class Spec:
    key: str
    entity: Entity
    categorical: bool
    states: tuple[str, ...]


class PredicateCompilerContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.survey = connect()
        cls.addClassCleanup(cls.survey.close)
        cls.concepts = build_concepts(cls.survey, temp_store_path())
        cls.rules = build_rules(cls.survey, cls.concepts)
        cls.specs = {}
        for key in CONCEPTS:
            concept = cls.concepts.get_concept(key)
            cls.specs[key] = Spec(
                key, concept.entity, concept.kind is Kind.CATEGORY, tuple(state.key for state in concept.states)
            )
        cls.populations = {}
        cls.samples = {}
        cls.households = {}
        for wave in range(1, 5):
            rows = cls.survey.execute('SELECT pid, hhid FROM person_wave WHERE wave = ? ORDER BY pid', [wave])
            links = {int(pid): int(hhid) if hhid is not None else None for pid, hhid in rows.fetchall()}
            cls.households[wave] = links
            cls.populations[wave] = frozenset(links)
            cls.samples[wave] = frozenset(sorted(links)[::SAMPLE_EVERY])
        cls.relations: dict[tuple[str, int, int], Mapping[int, ConceptValue]] = {}
        cls.numbers: dict[tuple[str, int], tuple[float, ...]] = {}

    def relation(self, key: str, wave: int, view_wave: int) -> Mapping[int, ConceptValue]:
        """The concept relation in `wave` for the view wave's sample, by person or household ID."""
        cache = (key, wave, view_wave)
        if cache not in self.relations:
            rows = self.concepts.values(key, wave, self.samples[view_wave])
            self.relations[cache] = {row.id: row for row in rows}
        return self.relations[cache]

    def value(self, key: str, wave: int, view_wave: int, pid: int) -> Value:
        """A person's value as the SQL reads it, built only from the concept relation and `person_wave`."""
        plan = self.concepts.plan(key, wave)
        if not plan.sources:
            return Missing(MissingReason.NOT_COLLECTED.value)
        identifier: int | None = pid
        if plan.entity is Entity.HOUSEHOLD:
            identifier = self.households[wave].get(pid) if wave in self.households else None
        row = self.relation(key, wave, view_wave).get(identifier) if identifier is not None else None
        if row is None:
            return Missing(MissingReason.NO_RECORD.value)
        if row.missing_reason is not None:
            return Missing(row.missing_reason.value)
        if plan.kind is Kind.CATEGORY:
            assert row.state is not None
            return row.state
        assert row.value is not None
        return row.value

    def observed_numbers(self, key: str) -> tuple[float, ...]:
        """Observed values of a number concept across waves, so bounds land exactly on real values."""
        if (key, 0) not in self.numbers:
            found: set[float] = set()
            for wave in self.concepts.bound_waves(key):
                found.update(
                    row.value
                    for row in self.concepts.values(key, wave, self.samples[wave])
                    if row.missing_reason is None and row.value is not None
                )
            self.numbers[(key, 0)] = tuple(sorted(found))
        return self.numbers[(key, 0)]

    def leaf(self, generator: random.Random) -> Leaf:
        spec = self.specs[generator.choice(CONCEPTS)]
        at: WaveRef = ViewWave() if generator.random() < 0.5 else FixedWave(generator.randint(1, 4))
        if generator.random() < 0.25:
            reasons = tuple(sorted(generator.sample(REASONS, generator.randint(0, 2))))
            return IsMissing(spec.key, reasons, at)
        if spec.categorical:
            return InStates(spec.key, tuple(generator.sample(spec.states, generator.randint(1, 2))), at)
        numbers = self.observed_numbers(spec.key)
        low, high = sorted(generator.sample(numbers, 2)) if len(numbers) > 1 else (numbers[0], numbers[0])
        shape = generator.choice(('closed', 'open_low', 'open_high'))
        return InRange(
            spec.key,
            None if shape == 'open_low' else low,
            None if shape == 'open_high' else high,
            generator.random() < 0.5,
            at,
        )

    def predicate(self, generator: random.Random) -> Predicate:
        leaves = tuple(self.leaf(generator) for _ in range(generator.randint(1, 3)))
        if len(leaves) == 1 and generator.random() < 0.3:
            return leaves[0]
        return And(leaves)

    def compound(self, generator: random.Random, depth: int = 0) -> Predicate:
        """A tree of AND, OR and NOT over conditions, at most three levels deep."""
        choice = generator.random() if depth < 3 else 1.0
        if choice < 0.25:
            return Not(self.compound(generator, depth + 1))
        if choice < 0.65:
            children = tuple(self.compound(generator, depth + 1) for _ in range(generator.randint(2, 3)))
            return Or(children) if generator.random() < 0.6 else And(children)
        return self.leaf(generator)

    def check(self, predicate: Predicate, view_wave: int) -> dict[int, Truth]:
        """Assert that SQL selects the sample's TRUE people, and return each sampled person's truth."""
        sample = self.samples[view_wave]
        self.assertEqual(self.rules.validate(predicate).errors, ())
        selected = self.rules.matching_people(predicate, view_wave)
        self.assertEqual(list(selected), sorted(set(selected)))
        self.assertLessEqual(set(selected), self.populations[view_wave])
        truths = {
            pid: self.rules.evaluate(predicate, view_wave, self.values(predicate, view_wave, pid)) for pid in sample
        }
        expected = {pid for pid, truth in truths.items() if truth is Truth.TRUE}
        with self.subTest(view_wave=view_wave, predicate=predicate):
            self.assertEqual(set(selected) & sample, expected)
        return truths

    def values(self, predicate: Predicate, view_wave: int, pid: int) -> Mapping[tuple[str, int], Value]:
        return Values(_readings(predicate, view_wave), lambda key, wave: self.value(key, wave, view_wave, pid))

    def test_sql_selection_equals_the_reference_evaluator(self) -> None:
        generator = random.Random(SEED)
        seen: Counter[str] = Counter()
        for view_wave in range(1, 5):
            for _ in range(PREDICATES_PER_WAVE):
                predicate = self.predicate(generator)
                truths = self.check(predicate, view_wave)
                selected = any(truth is Truth.TRUE for truth in truths.values())
                _count_coverage(seen, predicate, truths, selected, self.specs)
        for feature in (
            'and',
            'single condition',
            'in',
            'range',
            'missing',
            'missing any reason',
            'missing by reason',
            'open lower bound',
            'open upper bound',
            'closed range',
            'inclusive upper bound',
            'exclusive upper bound',
            'view wave',
            'fixed wave',
            'household concept',
            'not collected',
            'truth true',
            'truth false',
            'truth unknown',
            'nobody selected',
            'somebody selected',
        ):
            with self.subTest(feature=feature):
                self.assertGreater(seen[feature], 0)

    def test_compound_sql_selection_equals_the_reference_evaluator(self) -> None:
        generator = random.Random(COMPOUND_SEED)
        seen: Counter[str] = Counter()
        for view_wave in range(1, 5):
            for _ in range(COMPOUND_PREDICATES_PER_WAVE):
                predicate = self.compound(generator)
                truths = self.check(predicate, view_wave)
                for truth in set(truths.values()):
                    seen[f'truth {truth.value}'] += 1
                for node in _nodes(predicate):
                    if isinstance(node, Or | Not):
                        kind = 'or' if isinstance(node, Or) else 'not'
                        seen[kind] += 1
                        for pid in self.samples[view_wave]:
                            child = self.rules.evaluate(node, view_wave, self.values(node, view_wave, pid))
                            seen[f'{kind} {child.value}'] += 1
                    if isinstance(node, IsMissing):
                        seen['missing'] += 1
        for feature in ('or true', 'or false', 'or unknown', 'not true', 'not false', 'not unknown', 'missing'):
            with self.subTest(feature=feature):
                self.assertGreater(seen[feature], 0)
        for truth in Truth:
            with self.subTest(truth=truth):
                self.assertGreater(seen[f'truth {truth.value}'], 0)

    def test_fixture_compound_predicates_select_as_the_reference_evaluator(self) -> None:
        for case in CASES['compound']:
            parsed = self.rules.parse_filters([case['text']])
            assert parsed is not None
            for view_wave in range(1, 5):
                self.check(parsed, view_wave)

    def test_no_predicate_selects_everyone_in_the_wave(self) -> None:
        for view_wave in range(1, 5):
            with self.subTest(view_wave=view_wave):
                self.assertEqual(
                    self.rules.matching_people(None, view_wave), tuple(sorted(self.populations[view_wave]))
                )

    def test_temporal_rules_select_as_the_reference_evaluator(self) -> None:
        seen: Counter[str] = Counter()
        for text in TEMPORAL:
            predicate = self.rules.parse_rule(text).predicate
            for view_wave in range(1, 5):
                truths = self.check(predicate, view_wave)
                for truth in set(truths.values()):
                    seen[f'truth {truth.value}'] += 1
                if isinstance(ground(predicate, view_wave), bool):
                    seen['constant'] += 1
        changed = self.rules.parse_rule('exists waves a -> b: employment_status@a != employment_status@b').predicate
        for pid in self.samples[1]:
            values = self.values(changed, 1, pid)
            states = [values[('employment_status', wave)] for wave in range(1, 5)]
            if (
                any(isinstance(state, Missing) for state in states[1:3])
                and len({state for state in states if not isinstance(state, Missing)}) > 1
            ):
                seen[f'gap {self.rules.evaluate(changed, 1, values).value}'] += 1
        for feature in ('truth true', 'truth false', 'truth unknown', 'constant', 'gap unknown'):
            with self.subTest(feature=feature):
                self.assertGreater(seen[feature], 0)

    def test_explained_sql_selects_the_same_people(self) -> None:
        for text in (TEMPORAL[0], TEMPORAL[12], TEMPORAL[16], 'employment_status@first = employed and gender = female'):
            for view_wave in (1, 4):
                with self.subTest(text=text, view_wave=view_wave):
                    sql = self.rules.check(text, view_wave, count=False, sql=True, within=None).sql
                    assert sql is not None
                    self.assertNotIn('$', sql)
                    rows = self.survey.execute(sql).fetchall()
                    predicate = self.rules.parse_rule(text).predicate
                    self.assertEqual(
                        tuple(int(row[0]) for row in rows), self.rules.matching_people(predicate, view_wave)
                    )

    def test_a_query_past_its_timeout_is_interrupted(self) -> None:
        predicate = self.rules.parse_rule(TEMPORAL[3]).predicate
        plans = {(key, wave): self.concepts.plan(key, wave) for key, wave in readings(predicate, 4)}
        matcher = DuckDbPeopleMatcher(self.survey)
        started = time.perf_counter()
        with self.assertRaises(RuleTimeout):
            matcher.matching_people(ground(predicate, 4), 4, plans, 0.05)
        self.assertLess(time.perf_counter() - started, 1.0)
        self.assertEqual(len(matcher.matching_people(ground(predicate, 4), 4, plans, 30.0)), 10874)

    def test_household_conditions_read_the_persons_household_in_that_wave(self) -> None:
        predicate = And((InRange('household_residents', 1, 1, True, FixedWave(1)),))
        selected = set(self.rules.matching_people(predicate, 2))
        rows = self.survey.execute(
            """SELECT p.pid FROM person_wave p JOIN person_wave l ON l.pid = p.pid AND l.wave = 1
            JOIN household_derived h ON h.wave = 1 AND h.hhid = l.hhid WHERE p.wave = 2 AND h.hhsizer = 1"""
        ).fetchall()
        self.assertEqual(selected, {int(row[0]) for row in rows})
        self.assertTrue(selected)

    def test_a_wave_the_concept_does_not_collect_is_missing_as_not_collected(self) -> None:
        population = self.populations[2]
        self.assertEqual(self.rules.matching_people(InRange('net_worth', None, 0, True, ViewWave()), 2), ())
        missing = self.rules.matching_people(IsMissing('net_worth', ('not_collected',), ViewWave()), 2)
        self.assertEqual(set(missing), population)

    def test_invalid_predicates_and_waves_are_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, 'no concept is called'):
            self.rules.matching_people(InStates('no_such_concept', ('x',), ViewWave()), 4)
        with self.assertRaisesRegex(ValueError, 'wave 5 does not exist'):
            self.rules.matching_people(InStates('gender', ('male',), ViewWave()), 5)


def _readings(predicate: Predicate, view_wave: int) -> set[tuple[str, int]]:
    return set(readings(predicate, view_wave))


def _nodes(predicate: Predicate) -> tuple[Predicate, ...]:
    """The predicate and every node under it."""
    match predicate:
        case And(children) | Or(children):
            return (predicate, *(node for child in children for node in _nodes(child)))
        case Not(child):
            return (predicate, *_nodes(child))
        case _:
            return (predicate,)


def _leaves(predicate: Predicate) -> tuple[Leaf, ...]:
    return tuple(node for node in _nodes(predicate) if isinstance(node, InStates | InRange | IsMissing))


def _count_coverage(
    seen: Counter[str], predicate: Predicate, truths: Mapping[int, Truth], selected: bool, specs: Mapping[str, Spec]
) -> None:
    seen['and' if isinstance(predicate, And) else 'single condition'] += 1
    seen['somebody selected' if selected else 'nobody selected'] += 1
    for truth in set(truths.values()):
        seen[f'truth {truth.value}'] += 1
    for leaf in _leaves(predicate):
        seen['view wave' if isinstance(leaf.at, ViewWave) else 'fixed wave'] += 1
        if specs[leaf.concept].entity is Entity.HOUSEHOLD:
            seen['household concept'] += 1
        if leaf.concept == 'net_worth' and leaf.at != FixedWave(4):
            seen['not collected'] += 1
        match leaf:
            case InStates():
                seen['in'] += 1
            case InRange(_, minimum, maximum, upper_inclusive, _):
                seen['range'] += 1
                if minimum is None:
                    seen['open lower bound'] += 1
                if maximum is None:
                    seen['open upper bound'] += 1
                else:
                    seen['inclusive upper bound' if upper_inclusive else 'exclusive upper bound'] += 1
                if minimum is not None and maximum is not None:
                    seen['closed range'] += 1
            case IsMissing(_, reasons, _):
                seen['missing'] += 1
                seen['missing by reason' if reasons else 'missing any reason'] += 1


if __name__ == '__main__':
    unittest.main()
