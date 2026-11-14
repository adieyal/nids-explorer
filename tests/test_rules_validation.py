"""Predicate validation against concepts, with an in-memory fake for the concept lookup port and with the real one."""

import unittest

from explorer.composition import build_concepts, build_rules, connect
from explorer.modules.concepts import Concept, ConceptNotFound, Entity, Kind, State
from explorer.modules.rules import (
    And,
    FixedWave,
    InRange,
    InStates,
    IsMissing,
    Issue,
    Not,
    Or,
    Predicate,
    RulesFacade,
    ValidationReport,
    ViewWave,
)
from tests.user_concepts import temp_store_path

VIEW = ViewWave()
REASONS = frozenset({'not_collected', 'no_record', 'missing_code', 'out_of_range', 'unmapped'})


def concept(key: str, kind: Kind, states: tuple[str, ...] = ()) -> Concept:
    return Concept(key, key, Entity.PERSON, kind, '', '', tuple(State(state, state) for state in states), ())


EMPLOYMENT = concept('employment_status', Kind.CATEGORY, ('employed', 'unemployed_strict'))
INCOME = concept('household_income', Kind.MONEY)
HOURS = concept('weekly_work_hours', Kind.NUMBER)
WAVES = {'employment_status': (1, 2, 3, 4), 'household_income': (1, 2, 3, 4), 'weekly_work_hours': (2, 3)}


class FakeConcepts:
    """Its concepts have no bindings, so validation can only learn bound waves from `bound_waves`."""

    def __init__(self, *concepts: Concept) -> None:
        self._concepts = {item.key: item for item in concepts}

    def get_concept(self, key: str) -> Concept:
        try:
            return self._concepts[key]
        except KeyError:
            raise ConceptNotFound(key) from None

    def bound_waves(self, key: str) -> tuple[int, ...]:
        return WAVES[self.get_concept(key).key]

    def missing_reasons(self) -> frozenset[str]:
        return REASONS

    def revision(self) -> int:
        return 0


class NoPeople:
    def matching_people(self, predicate: object, view_wave: int, plans: object, timeout: float) -> tuple[int, ...]:
        raise AssertionError('validation must not select people')

    def explain(self, predicate: object, view_wave: int, plans: object) -> str:
        raise AssertionError('validation must not select people')


RULES = RulesFacade.from_ports(concepts=FakeConcepts(EMPLOYMENT, INCOME, HOURS), people=NoPeople())


def validate(predicate: Predicate) -> ValidationReport:
    return RULES.validate(predicate)


class ValidPredicateTest(unittest.TestCase):
    def test_valid_predicate_has_no_issues(self) -> None:
        predicate = And(
            (
                InStates('employment_status', ('employed',), VIEW),
                InRange('household_income', None, 5000, False, FixedWave(2)),
                InRange('weekly_work_hours', 10, 10, True, FixedWave(3)),
                IsMissing('employment_status', ('no_record', 'missing_code'), FixedWave(4)),
                IsMissing('household_income', (), VIEW),
            )
        )
        self.assertEqual(validate(predicate), ValidationReport((), ()))


class ValidationErrorTest(unittest.TestCase):
    def assert_only_error(self, predicate: Predicate, issue: Issue) -> None:
        report = validate(predicate)
        self.assertEqual(report.warnings, ())
        self.assertEqual([(found.concept, found.message) for found in report.errors], [(issue.concept, issue.message)])

    def test_unknown_concept(self) -> None:
        self.assert_only_error(InStates('age', ('young',), VIEW), Issue('age', "no concept is called 'age'"))
        self.assert_only_error(InRange('age', 13, 19, True, VIEW), Issue('age', "no concept is called 'age'"))
        self.assert_only_error(IsMissing('age', (), VIEW), Issue('age', "no concept is called 'age'"))

    def test_unknown_state(self) -> None:
        self.assert_only_error(
            InStates('employment_status', ('employed', 'retired'), VIEW),
            Issue('employment_status', "employment_status has no state 'retired'"),
        )

    def test_states_on_a_non_category_concept(self) -> None:
        self.assert_only_error(
            InStates('household_income', ('high',), VIEW),
            Issue('household_income', 'household_income is not a category concept; filter it by range'),
        )

    def test_range_on_a_category_concept(self) -> None:
        self.assert_only_error(
            InRange('employment_status', 1, 2, True, VIEW),
            Issue('employment_status', 'employment_status is a category concept; filter it by states'),
        )

    def test_minimum_above_maximum(self) -> None:
        self.assert_only_error(
            InRange('household_income', 5000, -1.5, True, VIEW),
            Issue('household_income', 'household_income range minimum 5000 is above maximum -1.5'),
        )

    def test_fixed_wave_outside_the_survey(self) -> None:
        for wave in (0, 5, 12):
            with self.subTest(wave=wave):
                self.assert_only_error(
                    InStates('employment_status', ('employed',), FixedWave(wave)),
                    Issue('employment_status', f'wave {wave} does not exist; waves run 1 to 4'),
                )

    def test_empty_and(self) -> None:
        self.assert_only_error(And(()), Issue(None, 'an AND needs at least one condition'))
        self.assert_only_error(
            And((InStates('employment_status', ('employed',), VIEW), And(()))),
            Issue(None, 'an AND needs at least one condition'),
        )

    def test_empty_or(self) -> None:
        self.assert_only_error(Or(()), Issue(None, 'an OR needs at least one condition'))
        self.assert_only_error(
            Not(Or((InStates('employment_status', ('employed',), VIEW), Or(())))),
            Issue(None, 'an OR needs at least one condition'),
        )

    def test_at_most_64_conditions(self) -> None:
        condition = InStates('employment_status', ('employed',), VIEW)
        self.assertEqual(validate(Or(tuple(condition for _ in range(64)))), ValidationReport((), ()))
        self.assert_only_error(
            And((Or(tuple(condition for _ in range(32))), Not(Or(tuple(condition for _ in range(33)))))),
            Issue(None, 'a rule may hold at most 64 conditions'),
        )

    def test_issues_inside_or_and_not_are_reported(self) -> None:
        report = validate(
            Or(
                (
                    Not(InStates('employment_status', ('retired',), FixedWave(1))),
                    And((Not(Not(InRange('age', 1, 2, True, VIEW))), InStates('weekly_work_hours', ('a',), VIEW))),
                    Not(IsMissing('weekly_work_hours', (), FixedWave(4))),
                )
            )
        )
        self.assertEqual(
            report.errors,
            (
                Issue('employment_status', "employment_status has no state 'retired'", (0, 0)),
                Issue('age', "no concept is called 'age'", (1, 0, 0, 0)),
                Issue('weekly_work_hours', 'weekly_work_hours is not a category concept; filter it by range', (1, 1)),
            ),
        )
        self.assertEqual(
            report.warnings,
            (
                Issue(
                    'weekly_work_hours',
                    'weekly_work_hours is not collected in wave 4, so every value there is missing',
                    (2, 0),
                ),
            ),
        )

    def test_unknown_missing_reason(self) -> None:
        self.assert_only_error(
            IsMissing('household_income', ('no_record', 'refused'), VIEW),
            Issue('household_income', "'refused' is not a missing reason"),
        )

    def test_errors_in_several_conditions_are_all_reported(self) -> None:
        report = validate(
            And(
                (
                    InStates('age', ('young',), FixedWave(9)),
                    InRange('household_income', 10, 1, True, VIEW),
                )
            )
        )
        self.assertEqual(
            report.errors,
            (
                Issue('age', 'wave 9 does not exist; waves run 1 to 4', (0,)),
                Issue('age', "no concept is called 'age'", (0,)),
                Issue('household_income', 'household_income range minimum 10 is above maximum 1', (1,)),
            ),
        )
        self.assertEqual(report.warnings, ())


class ValidationWarningTest(unittest.TestCase):
    def test_concept_not_bound_in_a_fixed_wave(self) -> None:
        warning = Issue(
            'weekly_work_hours', 'weekly_work_hours is not collected in wave 1, so every value there is missing', ()
        )
        for predicate in (
            InRange('weekly_work_hours', 0, 40, True, FixedWave(1)),
            IsMissing('weekly_work_hours', (), FixedWave(1)),
        ):
            with self.subTest(predicate=predicate):
                self.assertEqual(validate(predicate), ValidationReport((), (warning,)))

    def test_no_warning_for_the_view_wave_or_a_bound_wave(self) -> None:
        for at in (VIEW, FixedWave(2), FixedWave(3)):
            with self.subTest(at=at):
                self.assertEqual(validate(InRange('weekly_work_hours', 0, 40, True, at)), ValidationReport((), ()))


class RealConceptsTest(unittest.TestCase):
    def test_composition_wires_rules_with_the_concepts_facade(self) -> None:
        connection = connect()
        self.addCleanup(connection.close)
        rules = build_rules(connection, build_concepts(connection, temp_store_path()))
        valid = And(
            (
                InRange('age', 13, 19, True, VIEW),
                InStates('marital_status', ('divorced_separated',), FixedWave(2)),
                IsMissing('interview_outcome', ('no_record',), FixedWave(1)),
            )
        )
        self.assertEqual(rules.validate(valid), ValidationReport((), ()))
        self.assertEqual(
            rules.validate(IsMissing('net_worth', ('out_of_range',), FixedWave(2))),
            ValidationReport(
                (), (Issue('net_worth', 'net_worth is not collected in wave 2, so every value there is missing', ()),)
            ),
        )
        self.assertEqual(
            rules.validate(InStates('gender', ('unknown',), VIEW)),
            ValidationReport((Issue('gender', "gender has no state 'unknown'", ()),), ()),
        )


if __name__ == '__main__':
    unittest.main()
