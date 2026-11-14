"""The rules use cases of phase 5: checking a rule text, grounding before matching, and the revision-keyed cache, with
in-memory fakes for both ports (docs/design/phase5.md §3.4, §4)."""

from collections.abc import Mapping
import unittest

from explorer.modules.concepts import Concept, ConceptNotFound, Entity, Kind, State, ValuePlan
from explorer.modules.language import Exists, Or, Span, parse_rule
from explorer.modules.rules import Diagnostic, InStates, Predicate, RulesFacade, RuleTimeout, ViewWave
from explorer.modules.rules import FixedWave as Fixed

REASONS = frozenset({'not_collected', 'no_record', 'missing_code'})
GENDER = Concept(
    'gender', 'Gender', Entity.PERSON, Kind.CATEGORY, '', '', (State('female', 'F'), State('male', 'M')), ()
)
AGE = Concept('age', 'Age', Entity.PERSON, Kind.NUMBER, 'years', '', (), ())


class FakeConcepts:
    def __init__(self) -> None:
        self.concepts = {item.key: item for item in (GENDER, AGE)}
        self.current = 0

    def get_concept(self, key: str) -> Concept:
        try:
            return self.concepts[key]
        except KeyError:
            raise ConceptNotFound(key) from None

    def bound_waves(self, key: str) -> tuple[int, ...]:
        return (1, 2, 3, 4)

    def missing_reasons(self) -> frozenset[str]:
        return REASONS

    def plan(self, key: str, wave: int) -> ValuePlan:
        concept = self.get_concept(key)
        return ValuePlan(
            concept=key, wave=wave, entity=concept.entity, kind=concept.kind, sources=(), minimum=None, maximum=None
        )

    def revision(self) -> int:
        return self.current


class FakePeople:
    """Everyone in a wave is people 1 to 10; a predicate selects the even ones, `True` all and `False` none."""

    def __init__(self) -> None:
        self.calls: list[tuple[Predicate | bool | None, int, frozenset[tuple[str, int]], float]] = []
        self.slow = False

    def matching_people(
        self,
        predicate: Predicate | bool | None,
        view_wave: int,
        plans: Mapping[tuple[str, int], ValuePlan],
        timeout: float,
    ) -> tuple[int, ...]:
        self.calls.append((predicate, view_wave, frozenset(plans), timeout))
        if self.slow and predicate is not None:
            raise RuleTimeout(timeout)
        if predicate is None or predicate is True:
            return tuple(range(1, 11))
        if predicate is False:
            return ()
        return (2, 4, 6, 8, 10)

    def explain(
        self, predicate: Predicate | bool | None, view_wave: int, plans: Mapping[tuple[str, int], ValuePlan]
    ) -> str:
        return f'SELECT pid -- {sorted(plans)}'


class CheckTest(unittest.TestCase):
    def setUp(self) -> None:
        self.concepts = FakeConcepts()
        self.people = FakePeople()
        self.rules = RulesFacade.from_ports(concepts=self.concepts, people=self.people)

    def test_a_syntax_error_has_its_span(self) -> None:
        result = self.rules.check('gender = ', 1, count=True, sql=True, within=None)
        self.assertEqual(len(result.errors), 1)
        self.assertEqual(result.errors[0].span, Span(7, 8))
        self.assertEqual(
            (result.predicate, result.filters, result.readable, result.count, result.population, result.sql),
            (None, None, None, None, None, None),
        )
        self.assertEqual(self.people.calls, [])

    def test_a_validation_error_points_at_its_node(self) -> None:
        text = 'age >= 18 and mariatl_status = married'
        result = self.rules.check(text, 1, count=True, sql=True, within=None)
        self.assertEqual(
            result.errors, (Diagnostic("no concept is called 'mariatl_status'", 'mariatl_status', Span(14, 38)),)
        )
        self.assertIsNone(result.count)
        self.assertEqual(self.people.calls, [])

    def test_counts_within_a_cohort_and_writes_back_both_styles(self) -> None:
        result = self.rules.check(
            'gender = female and age >= 18', 2, count=True, sql=False, within=frozenset({1, 2, 3, 4})
        )
        self.assertEqual(result.errors, ())
        self.assertEqual(result.filters, ('gender:female', 'age:18..'))
        self.assertEqual(result.readable, 'gender = female and age >= 18')
        self.assertEqual((result.count, result.population, result.sql), (2, 4, None))
        self.assertIsNotNone(result.elapsed_ms)
        self.assertEqual({call[3] for call in self.people.calls}, {5.0})

    def test_a_single_condition_is_one_filter(self) -> None:
        result = self.rules.check('gender = female', 1, count=False, sql=False, within=None)
        self.assertEqual(result.filters, ('gender:female',))
        self.assertEqual((result.count, result.population, result.elapsed_ms), (None, None, None))
        self.assertEqual(self.people.calls, [])

    def test_sql_is_explained_for_the_ground_rule(self) -> None:
        result = self.rules.check('exists wave view < a: gender@a = female', 3, count=False, sql=True, within=None)
        self.assertEqual(result.sql, "SELECT pid -- [('gender', 4)]")

    def test_a_timeout_is_an_error_but_keeps_the_texts(self) -> None:
        self.people.slow = True
        result = self.rules.check('gender = female', 1, count=True, sql=True, within=None)
        self.assertEqual(
            result.errors,
            (Diagnostic('counting stopped after 5 s; simplify the rule or save it as a cohort', None, None),),
        )
        self.assertEqual(result.filters, ('gender:female',))
        self.assertIsNotNone(result.sql)
        self.assertIsNone(result.count)

    def test_warnings_pass_through(self) -> None:
        result = self.rules.check('every wave view < a: gender@a = female', 4, count=True, sql=False, within=None)
        self.assertEqual(result.errors, ())
        self.assertIn(
            'with view wave 4, nothing comes after it, so this every is TRUE', [w.message for w in result.warnings]
        )
        self.assertEqual((result.count, result.population), (10, 10))

    def test_an_unknown_wave_raises(self) -> None:
        with self.assertRaises(ValueError):
            self.rules.check('gender = female', 5, count=True, sql=False, within=None)


class MatchingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.concepts = FakeConcepts()
        self.people = FakePeople()
        self.rules = RulesFacade.from_ports(concepts=self.concepts, people=self.people)

    def test_the_port_receives_the_ground_rule_and_its_readings(self) -> None:
        self.rules.matching_people(parse_rule('exists wave a: gender@a = female').predicate, 1)
        predicate, wave, plans, timeout = self.people.calls[-1]
        self.assertEqual(predicate, Or(tuple(InStates('gender', ('female',), Fixed(wave)) for wave in (1, 2, 3, 4))))
        self.assertEqual((wave, plans, timeout), (1, frozenset(('gender', wave) for wave in (1, 2, 3, 4)), 30.0))
        self.rules.matching_people(parse_rule('exists wave view < a: gender@a = female').predicate, 4)
        self.assertIs(self.people.calls[-1][0], False)

    def test_validation_errors_still_raise(self) -> None:
        with self.assertRaises(ValueError):
            self.rules.matching_people(InStates('gender', ('unknown',), ViewWave()), 1)

    def test_the_cache_expires_when_the_concept_revision_changes(self) -> None:
        predicate = InStates('gender', ('female',), ViewWave())
        self.rules.matching_people(predicate, 1)
        self.rules.matching_people(predicate, 1)
        self.assertEqual(len(self.people.calls), 1)
        self.concepts.current = 1
        self.assertEqual(self.rules.revision(), 1)
        self.rules.matching_people(predicate, 1)
        self.assertEqual(len(self.people.calls), 2)

    def test_quantified_rules_are_not_matched_unground(self) -> None:
        self.rules.matching_people(parse_rule('every wave a: gender@a = female').predicate, 2)
        self.assertNotIsInstance(self.people.calls[-1][0], Exists)


if __name__ == '__main__':
    unittest.main()
