"""Concept validation rules and facade operations, with in-memory fakes for both ports."""

from collections.abc import Collection, Iterable
from dataclasses import replace
import unittest

from explorer.modules.concepts import (
    Binding,
    Concept,
    ConceptNotFound,
    ConceptsFacade,
    Entity,
    Issue,
    Kind,
    Severity,
    Source,
    SourceVariable,
    State,
    ValidationReport,
)

ADULT = Source('adult', 'a_marstt', 'adult')
DERIVED = Source('individual_derived', 'best_marstt', 'individual_derived')
LABELS = {-9: "Don't know", -3: 'Missing', 1: 'Married', 4: 'Divorced or separated'}


def binding(waves: tuple[int, ...], *sources: Source, **changes: object) -> Binding:
    base = Binding(
        waves=waves,
        sources=sources,
        missing=frozenset({-9, -3}),
        codes={1: 'married', 4: 'divorced_separated'},
        dropped={},
        minimum=None,
        maximum=None,
    )
    return replace(base, **changes)


def marital(*bindings: Binding) -> Concept:
    return Concept(
        'marital_status',
        'Marital status',
        Entity.PERSON,
        Kind.CATEGORY,
        '',
        '',
        (State('married', 'Married'), State('divorced_separated', 'Divorced or separated')),
        bindings,
    )


def income(*bindings: Binding) -> Concept:
    return Concept(
        'household_income', 'Monthly household income', Entity.HOUSEHOLD, Kind.MONEY, 'per month', '', (), bindings
    )


class FakeConcepts:
    def __init__(self, *concepts: Concept) -> None:
        self.concepts = concepts

    def all(self) -> tuple[Concept, ...]:
        return self.concepts


class FakeCatalogue:
    def __init__(self, *variables: SourceVariable) -> None:
        self.entries = variables
        self.requested: set[tuple[str, str]] = set()

    def variables(self, columns: Collection[tuple[str, str]]) -> tuple[SourceVariable, ...]:
        self.requested |= set(columns)
        return tuple(entry for entry in self.entries if (entry.module, entry.column) in columns)


def entry(wave: int, source: Source, codes: dict[int, str] = LABELS) -> SourceVariable:
    return SourceVariable(wave, source.module, source.column, codes)


def report(*concepts: Concept, variables: tuple[SourceVariable, ...] = ()) -> ValidationReport:
    return ConceptsFacade.from_ports(concepts=FakeConcepts(*concepts), catalogue=FakeCatalogue(*variables)).validate()


def messages(issues: Iterable[Issue]) -> list[tuple[int | None, str]]:
    return [(issue.wave, issue.message) for issue in issues]


class ValidationTests(unittest.TestCase):
    def test_valid_definitions_have_no_issues(self) -> None:
        result = report(
            marital(binding((1, 2), ADULT), binding((3,), DERIVED)),
            variables=(entry(1, ADULT), entry(2, ADULT), entry(3, DERIVED)),
        )
        self.assertEqual((result.errors, result.warnings), ((), ()))

    def test_empty_inputs_have_no_issues(self) -> None:
        self.assertEqual(report(), report(variables=(entry(1, ADULT),)))
        self.assertEqual(report().errors + report().warnings, ())

    def test_bound_column_missing_from_dictionary_for_that_wave_and_module(self) -> None:
        elsewhere = SourceVariable(2, 'child', 'a_marstt', LABELS)
        result = report(marital(binding((1, 2), ADULT)), variables=(entry(1, ADULT), elsewhere))
        self.assertEqual(messages(result.errors), [(2, 'adult.a_marstt is not in the variable dictionary')])
        self.assertEqual(result.errors[0].severity, Severity.ERROR)
        self.assertEqual(result.errors[0].concept, 'marital_status')

    def test_unmapped_non_missing_code_is_an_error(self) -> None:
        labels = {**LABELS, 5: 'Never married'}
        result = report(marital(binding((1,), ADULT)), variables=(entry(1, ADULT, labels),))
        self.assertEqual(
            messages(result.errors),
            [(1, "adult.a_marstt code 5 ('Never married') is neither missing, mapped nor dropped")],
        )

    def test_explicitly_dropped_code_is_accepted(self) -> None:
        labels = {**LABELS, 5: 'Never married'}
        result = report(
            marital(binding((1,), ADULT, dropped={5: 'Not asked of this group'})), variables=(entry(1, ADULT, labels),)
        )
        self.assertEqual(result.errors, ())

    def test_code_mapped_to_undefined_state_is_an_error(self) -> None:
        result = report(
            marital(binding((1,), ADULT, codes={1: 'married', 4: 'divorced'})), variables=(entry(1, ADULT),)
        )
        self.assertEqual(
            messages(result.errors), [(None, "code 4 in the binding for waves [1] maps to undefined state 'divorced'")]
        )

    def test_column_in_unbound_wave_is_a_warning(self) -> None:
        result = report(marital(binding((1,), ADULT)), variables=(entry(1, ADULT), entry(2, ADULT)))
        self.assertEqual(result.errors, ())
        self.assertEqual(
            messages(result.warnings), [(2, 'adult.a_marstt exists in wave 2, which the concept does not bind')]
        )
        self.assertEqual(result.warnings[0].severity, Severity.WARNING)

    def test_numeric_concepts_do_not_require_codes_to_be_mapped(self) -> None:
        source = Source('household_derived', 'hhincome', 'household_derived')
        result = report(
            income(binding((1,), source, codes={}, minimum=0.0)),
            variables=(entry(1, source, {-9: "Don't know", 1: 'Scale point 1'}),),
        )
        self.assertEqual((result.errors, result.warnings), ((), ()))

    def test_duplicate_keys_and_waves_are_errors(self) -> None:
        concept = marital(binding((1,), ADULT), binding((1,), ADULT))
        result = report(concept, concept, variables=(entry(1, ADULT),))
        self.assertIn((1, 'wave is bound more than once'), messages(result.errors))
        self.assertIn((None, 'concept key is defined more than once'), messages(result.errors))


class FacadeTests(unittest.TestCase):
    def test_list_get_and_missing_key(self) -> None:
        concept = marital(binding((1,), ADULT))
        facade = ConceptsFacade.from_ports(concepts=FakeConcepts(concept, income()), catalogue=FakeCatalogue())
        self.assertEqual([item.key for item in facade.list_concepts()], ['marital_status', 'household_income'])
        self.assertIs(facade.get_concept('marital_status'), concept)
        with self.assertRaises(ConceptNotFound):
            facade.get_concept('marital')

    def test_validate_requests_only_bound_columns(self) -> None:
        catalogue = FakeCatalogue()
        ConceptsFacade.from_ports(
            concepts=FakeConcepts(marital(binding((1,), ADULT, DERIVED))), catalogue=catalogue
        ).validate()
        self.assertEqual(catalogue.requested, {('adult', 'a_marstt'), ('individual_derived', 'best_marstt')})


if __name__ == '__main__':
    unittest.main()
