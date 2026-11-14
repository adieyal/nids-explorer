"""Contract: the relational SQL selects and derives what the reference evaluator says (docs/design/phase6.md §13, §14).

For a sample of people in each view wave, the evaluator is given values and household facts built from sources that
are independent of the SQL under test: concept relations for each person's own and relatives' values, the kinship
adapter's reading of the roster for who the relatives are and where people are resident, and `continuing()` for which
households continue which. The SQL must select exactly the people for whom `evaluate` says TRUE, and a derived
concept's state, value and reason must equal `derive`. Read-only on the survey file."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from functools import cache
import unittest

from explorer.composition import build_concepts, build_rules, connect
from explorer.modules.concepts import DerivedPlan, Entity, FrozenMap, Kind, ValuePlan
from explorer.modules.households import Link, continuing
from explorer.modules.language import (
    Compare,
    Definition,
    Flag,
    Formula,
    HouseholdAt,
    HouseholdFacts,
    HouseholdLink,
    InStates,
    Missing,
    Moved,
    Number,
    Overlap,
    Predicate,
    PreviousWave,
    Reading,
    ReadingKey,
    ReadingValue,
    Relation,
    Relative,
    Truth,
    ViewWave,
    definition_readings,
    derive,
    evaluate,
    readings,
)
from explorer.persistence.duckdb.concepts.values import relation
from explorer.persistence.duckdb.households.graph import LINKS_SQL
from explorer.persistence.duckdb.kinship.relatives import DuckDbRelatives
from tests.user_concepts import temp_store_path

SAMPLE_EVERY = 41
RULES = (
    'mother.employment_status@2 = employed',
    'mother.employment_status:employed@2',
    'mother.age > 40',
    'father.age < 30 or mother.age < 30',
    'partner.highest_education is missing(no_relative)',
    'partner.age is missing',
    'mother.age is missing(no_record)',
    'not mother.employment_status@view = employed',
    'father.employment_status@4 = employed and employment_status = employed',
    'mother.age@first > 60',
    'father.age@last < 40',
    'mother.age > age',
    'mother.household_residents < 2',
    'partner.marital_status@view = married and marital_status@view = married',
    'moved(1, 2)',
    'moved(3, 3)',
    'not moved(1, 4)',
    'moved(view, 4) or moved(1, view)',
    'moved(4, 2)',
    'exists waves a -> b: moved(a, b)',
    'exists waves a < b: moved(a, b)',
    'every waves a -> b: not moved(a, b)',
    'resident_overlap(household@1, household@2) < 0.5',
    'resident_overlap(household@2, household@1) < 0.5',
    'resident_overlap(household@view, household@4) = 1',
    'resident_overlap(household@3, household@3) = 1',
    'exists waves a < b: resident_overlap(household@a, household@b) < 0.5',
    'resident_overlap(household@1, household@4) >= 0.5 and not moved(1, 4)',
    'moved(1, 2) and mother.age > 30',
)
DEFINITIONS = {
    'moved since previous': Flag(Moved(PreviousWave(), ViewWave())),
    'moved with the persons household overlap': Flag(
        Compare(Overlap(HouseholdAt(PreviousWave()), HouseholdAt(ViewWave())), Relation.LESS, Number(0.5))
    ),
    'mother employed': Flag(InStates('employment_status', ('employed',), ViewWave(), of=Relative.MOTHER)),
    'became employed': Flag(
        Compare(
            Reading('employment_status', PreviousWave()),
            Relation.NOT_EQUAL,
            Reading('employment_status', ViewWave()),
        )
    ),
    'overlap share': Formula(Overlap(HouseholdAt(PreviousWave()), HouseholdAt(ViewWave()))),
    'mothers age': Formula(Reading('age', ViewWave(), of=Relative.MOTHER)),
}


def _keys(predicate: Predicate, view_wave: int) -> set[ReadingKey]:
    return set(readings(predicate, view_wave))


class Values(Mapping[ReadingKey, ReadingValue]):
    """A person's values, read when the evaluator asks: a rule part that grounds to a constant reads values that
    `readings` leaves out, because the SQL never needs them."""

    def __init__(self, keys: set[ReadingKey], read: Callable[..., ReadingValue]) -> None:
        self._keys = keys
        self._read = read

    def __getitem__(self, key: ReadingKey) -> ReadingValue:
        return self._read(*key)

    def __iter__(self) -> Iterator[ReadingKey]:
        return iter(self._keys)

    def __len__(self) -> int:
        return len(self._keys)


class Contract(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.survey = connect()
        cls.addClassCleanup(cls.survey.close)
        cls.concepts = build_concepts(cls.survey, temp_store_path())
        cls.rules = build_rules(cls.survey, cls.concepts)
        cls.reader = DuckDbRelatives(cls.survey)
        cls.hhid = {
            (int(wave), int(pid)): None if hhid is None else int(hhid)
            for wave, pid, hhid in cls.survey.execute('SELECT wave, pid, hhid FROM person_wave').fetchall()
        }
        rows = cls.survey.execute(LINKS_SQL).fetchall()
        continues = continuing([Link(int(a), int(b), int(c), int(d), int(shared)) for a, b, c, d, shared, *_ in rows])
        cls.links = {
            (int(a), int(b), int(c), int(d)): HouseholdLink(
                int(shared), int(first), int(second), (int(a), int(b), int(c), int(d)) in continues
            )
            for a, b, c, d, shared, first, second, _ in rows
        }
        cls.samples = {
            wave: frozenset(sorted(pid for (at, pid) in cls.hhid if at == wave)[::SAMPLE_EVERY]) for wave in range(1, 5)
        }

    @cache  # noqa: B019 -- the test class lives for the run
    def relatives(self, pid: int) -> dict[int, tuple[int | None, dict[Relative, int | None]]]:
        """wave -> (resident hhid, relative -> linked pid), from the kinship adapter's reading of the roster."""
        return {
            wave: (hhid, {link.relative: link.pid for link in links})
            for wave, hhid, links in self.reader.relatives(pid)
        }

    @cache  # noqa: B019
    def concept_values(self, key: str, wave: int) -> dict[int, tuple[str | None, float | None, str | None]]:
        return {
            row.id: (row.state, row.value, row.missing_reason.value if row.missing_reason else None)
            for row in self.concepts.values(key, wave, None)
        }

    def own(self, key: str, wave: int, pid: int) -> ReadingValue:
        """The person's value of a concept in a wave from the concept relation and `person_wave`, as the SQL reads."""
        plan = self.concepts.plan(key, wave)
        if not plan.collected:
            return Missing('not_collected')
        identifier = pid if plan.entity is Entity.PERSON else self.hhid.get((wave, pid))
        found = self.concept_values(key, wave).get(identifier) if identifier is not None else None
        if found is None:
            return Missing('no_record')
        state, value, reason = found
        if reason is not None:
            return Missing(reason)
        if plan.kind is Kind.CATEGORY:
            assert state is not None
            return state
        assert value is not None
        return value

    def relative(self, key: str, wave: int, pid: int, relative: Relative) -> ReadingValue:
        """§2.3: `no_record` without a record, `no_relative` without a linked one, else the relative's value."""
        if (wave, pid) not in self.hhid:
            return Missing('no_record')
        linked = self.relatives(pid)[wave][1].get(relative)
        if linked is None:
            return Missing('no_relative')
        return self.own(key, wave, linked)

    def value(self, key: str, wave: int, relative: Relative | None, pid: int) -> ReadingValue:
        return self.own(key, wave, pid) if relative is None else self.relative(key, wave, pid, relative)

    def facts(self, pid: int) -> HouseholdFacts:
        resident = {wave: hhid for wave, (hhid, _) in self.relatives(pid).items() if hhid is not None}
        return HouseholdFacts(resident, self.links)

    def read(self, pid: int) -> Callable[..., ReadingValue]:
        def read(key: str, wave: int, relative: Relative | None = None) -> ReadingValue:
            return self.value(key, wave, relative, pid)

        return read


class RuleContractTests(Contract):
    def test_every_rule_selects_the_people_the_evaluator_says_are_true(self) -> None:
        seen: Counter[str] = Counter()
        for text in RULES:
            predicate = self.rules.parse_rule(text).predicate
            for view_wave in range(1, 5):
                with self.subTest(text=text, view_wave=view_wave):
                    selected = set(self.rules.matching_people(predicate, view_wave))
                    sample = self.samples[view_wave]
                    truths = {}
                    for pid in sample:
                        values = Values(_keys(predicate, view_wave), self.read(pid))
                        truths[pid] = evaluate(predicate, view_wave, values, self.facts(pid))
                    expected = {pid for pid, truth in truths.items() if truth is Truth.TRUE}
                    self.assertEqual(selected & sample, expected)
                    for truth in set(truths.values()):
                        seen[f'{text} {truth.value}'] += 1
        # Every rule is exercised: the sample selects somebody for most, and never every rule is empty.
        selected_somebody = {text for text in RULES if any(f'{text} true' in key for key in seen)}
        self.assertGreater(len(selected_somebody), len(RULES) // 2)
        for text in ('moved(1, 2)', 'mother.age > 40', 'resident_overlap(household@1, household@2) < 0.5'):
            self.assertGreater(seen[f'{text} true'], 0, text)
            self.assertGreater(seen[f'{text} false'], 0, text)
        self.assertGreater(seen['moved(1, 2) unknown'], 0)
        self.assertGreater(seen['mother.age > 40 unknown'], 0)


class DerivedContractTests(Contract):
    def derived(self, definition: Definition, wave: int) -> ValuePlan:
        inputs = FrozenMap(
            {(key, at): self.concepts.plan(key, at) for key, at, *_ in definition_readings(definition, wave)}
        )
        kind = Kind.NUMBER if isinstance(definition, Formula) else Kind.CATEGORY
        return ValuePlan('x', wave, Entity.PERSON, kind, (), None, None, derivation=DerivedPlan(definition, inputs))

    def test_a_derived_concepts_value_equals_the_evaluators(self) -> None:
        seen: Counter[str] = Counter()
        for name, definition in DEFINITIONS.items():
            for wave in (2, 3, 4):
                with self.subTest(definition=name, wave=wave):
                    plan = self.derived(definition, wave)
                    compiled = relation(plan, None)
                    rows = {
                        int(row[0]): row[1:]
                        for row in self.survey.execute(
                            f'SELECT id, state, value, missing_reason FROM ({compiled.sql})', dict(compiled.parameters)
                        ).fetchall()
                    }
                    for pid in self.samples[wave]:
                        values = Values(set(definition_readings(definition, wave)), self.read(pid))
                        want = derive(definition, wave, values, (), self.facts(pid))
                        state, value, reason = rows[pid]
                        if isinstance(want, Missing):
                            got: ReadingValue = Missing(reason)
                        else:
                            got = state if isinstance(want, str) else value
                        if isinstance(want, float):
                            self.assertAlmostEqual(want, got, msg=(pid, name), places=9)  # type: ignore[arg-type]
                        else:
                            self.assertEqual(want, got, (pid, wave, name))
                        seen[f'{name} {type(want).__name__}'] += 1
        for name in ('moved since previous', 'overlap share', 'mothers age'):
            self.assertGreater(sum(count for key, count in seen.items() if key.startswith(name)), 0)
        self.assertGreater(seen['moved since previous str'], 0)
        self.assertGreater(seen['moved since previous Missing'], 0)
        self.assertGreater(seen['overlap share float'], 0)


if __name__ == '__main__':
    unittest.main()
