"""Predicate validation against concepts, with an in-memory fake for the concept lookup port."""

import unittest

from explorer.modules.concepts import Binding, Concept, ConceptNotFound, Entity, Kind, State
from explorer.modules.rules import (
    And,
    FixedWave,
    InRange,
    InStates,
    IsMissing,
    Issue,
    Predicate,
    RulesFacade,
    ValidationReport,
    ViewWave,
)

VIEW = ViewWave()
REASONS = frozenset({'not_collected', 'no_record', 'missing_code', 'out_of_range', 'unmapped'})


def concept(key: str, kind: Kind, waves: tuple[int, ...], states: tuple[str, ...] = ()) -> Concept:
    binding = Binding(waves, (), frozenset(), {}, {}, None, None)
    return Concept(key, key, Entity.PERSON, kind, '', '', tuple(State(state, state) for state in states), (binding,))


EMPLOYMENT = concept('employment_status', Kind.CATEGORY, (1, 2, 3, 4), ('employed', 'unemployed_strict'))
INCOME = concept('household_income', Kind.MONEY, (1, 2, 3, 4))
HOURS = concept('weekly_work_hours', Kind.NUMBER, (2, 3))


class FakeConcepts:
    def __init__(self, *concepts: Concept) -> None:
        self._concepts = {item.key: item for item in concepts}

    def get_concept(self, key: str) -> Concept:
        try:
            return self._concepts[key]
        except KeyError:
            raise ConceptNotFound(key) from None

    def missing_reasons(self) -> frozenset[str]:
        return REASONS


RULES = RulesFacade.from_ports(concepts=FakeConcepts(EMPLOYMENT, INCOME, HOURS))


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
        self.assertEqual(validate(predicate), ValidationReport((issue,), ()))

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
                Issue('age', 'wave 9 does not exist; waves run 1 to 4'),
                Issue('age', "no concept is called 'age'"),
                Issue('household_income', 'household_income range minimum 10 is above maximum 1'),
            ),
        )
        self.assertEqual(report.warnings, ())


class ValidationWarningTest(unittest.TestCase):
    def test_concept_not_bound_in_a_fixed_wave(self) -> None:
        warning = Issue(
            'weekly_work_hours', 'weekly_work_hours is not collected in wave 1, so every value there is missing'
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


if __name__ == '__main__':
    unittest.main()
