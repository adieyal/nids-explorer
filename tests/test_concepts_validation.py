"""Concept validation rules, value plans and facade operations, with in-memory fakes for the ports."""

from collections.abc import Collection, Iterable
from dataclasses import replace
import unittest

from explorer.composition import check_concepts
from explorer.modules.concepts import (
    Binding,
    Concept,
    ConceptDefinitionError,
    ConceptNotFound,
    ConceptsFacade,
    ConceptValue,
    Entity,
    FrozenMap,
    Issue,
    Kind,
    RawVariable,
    Severity,
    Source,
    SourceVariable,
    State,
    SurveyModule,
    ValidationReport,
    ValuePlan,
)
from tests.user_concepts import MemoryUserConceptStore

LABELS = {-9: "Don't know", -3: 'Missing', 1: 'Married', 4: 'Divorced or separated'}


def source(module: SurveyModule, column: str, **changes: object) -> Source:
    base = Source(
        module=module,
        column=column,
        group=str(module),
        missing=frozenset({-9, -3}),
        codes=FrozenMap({1: 'married', 4: 'divorced_separated'}),
        dropped=FrozenMap(),
    )
    return replace(base, **changes)


ADULT = source(SurveyModule.ADULT, 'a_marstt')
DERIVED = source(SurveyModule.INDIVIDUAL_DERIVED, 'best_marstt')
INCOME = source(SurveyModule.HOUSEHOLD_DERIVED, 'hhincome', codes=FrozenMap(), missing=frozenset({-9}))


def binding(waves: tuple[int, ...], *sources: Source, **changes: object) -> Binding:
    return replace(Binding(waves=waves, sources=sources, minimum=None, maximum=None), **changes)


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
        self.requested: set[tuple[SurveyModule, str]] = set()

    def variables(self, columns: Collection[tuple[SurveyModule, str]]) -> tuple[SourceVariable, ...]:
        self.requested |= set(columns)
        return tuple(entry for entry in self.entries if (entry.module, entry.column) in columns)


class FakeValues:
    def __init__(self) -> None:
        self.plans: list[tuple[ValuePlan, frozenset[int] | None]] = []

    def values(self, plan: ValuePlan, persons: frozenset[int] | None) -> tuple[ConceptValue, ...]:
        self.plans.append((plan, persons))
        return (ConceptValue(1, plan.wave, 4.0, 'divorced_separated', None, plan.sources[0]),)


class NoRawVariables:
    def variables(self) -> tuple[RawVariable, ...]:
        return ()

    def observed(self, module: SurveyModule, column: str, wave: int, limit: int) -> tuple[float, ...]:
        raise AssertionError('no column is observed')


def entry(wave: int, item: Source, codes: dict[int, str] = LABELS) -> SourceVariable:
    return SourceVariable(wave, item.module, item.column, codes)


def facade(*concepts: Concept, variables: tuple[SourceVariable, ...] = ()) -> ConceptsFacade:
    return ConceptsFacade.from_ports(
        concepts=FakeConcepts(*concepts),
        catalogue=FakeCatalogue(*variables),
        values=FakeValues(),
        raw=NoRawVariables(),
        user_concepts=MemoryUserConceptStore(),
    )


def report(*concepts: Concept, variables: tuple[SourceVariable, ...] = ()) -> ValidationReport:
    return facade(*concepts, variables=variables).validate()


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
        elsewhere = SourceVariable(2, SurveyModule.CHILD, 'a_marstt', LABELS)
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
        dropped = replace(ADULT, dropped=FrozenMap({5: 'Not asked of this group'}))
        result = report(marital(binding((1,), dropped)), variables=(entry(1, ADULT, labels),))
        self.assertEqual(result.errors, ())

    def test_code_mapped_to_undefined_state_is_an_error(self) -> None:
        wrong = replace(ADULT, codes=FrozenMap({1: 'married', 4: 'divorced'}))
        result = report(marital(binding((1,), wrong)), variables=(entry(1, ADULT),))
        self.assertEqual(
            messages(result.errors),
            [(None, "adult.a_marstt code 4 in the binding for waves [1] maps to undefined state 'divorced'")],
        )

    def test_mapped_code_must_be_labelled_by_that_source(self) -> None:
        unlabelled = replace(ADULT, codes=FrozenMap({1: 'married', 4: 'divorced_separated', 7: 'married'}))
        result = report(marital(binding((1,), unlabelled)), variables=(entry(1, ADULT),))
        self.assertEqual(
            messages(result.errors), [(1, 'adult.a_marstt maps code 7, which the dictionary does not label')]
        )

    def test_codes_belong_to_each_source_not_the_binding(self) -> None:
        """A child-only code mapped for the child source is neither required nor valid for the adult source."""
        child = source(
            SurveyModule.CHILD, 'c_marstt', codes=FrozenMap({1: 'married', 4: 'divorced_separated', 9: 'married'})
        )
        child_labels = {**LABELS, 9: 'Other'}
        variables = (entry(1, ADULT), entry(1, child, child_labels))
        self.assertEqual(report(marital(binding((1,), ADULT, child)), variables=variables).errors, ())
        adult_with_child_code = replace(ADULT, codes=child.codes)
        result = report(marital(binding((1,), adult_with_child_code, child)), variables=variables)
        self.assertEqual(
            messages(result.errors), [(1, 'adult.a_marstt maps code 9, which the dictionary does not label')]
        )

    def test_minimum_above_maximum_is_an_error(self) -> None:
        result = report(income(binding((1,), INCOME, minimum=10.0, maximum=5.0)), variables=(entry(1, INCOME),))
        self.assertEqual(messages(result.errors), [(None, 'the binding for waves [1] has min 10.0 above max 5.0')])
        equal = report(income(binding((1,), INCOME, minimum=5.0, maximum=5.0)), variables=(entry(1, INCOME),))
        self.assertEqual(equal.errors, ())

    def test_buckets_must_increase_and_belong_to_numbers(self) -> None:
        variables = (entry(1, INCOME),)
        good = report(replace(income(binding((1,), INCOME)), buckets=(0.0, 2000.0)), variables=variables)
        self.assertEqual(good.errors, ())
        flat = report(replace(income(binding((1,), INCOME)), buckets=(0.0, 5.0, 5.0)), variables=variables)
        self.assertEqual(messages(flat.errors), [(None, 'bucket edges [0.0, 5.0, 5.0] are not strictly increasing')])
        category = report(replace(marital(binding((1,), ADULT)), buckets=(1.0, 2.0)), variables=(entry(1, ADULT),))
        self.assertEqual(messages(category.errors), [(None, 'only number and money concepts have buckets')])

    def test_entity_must_match_the_source_module(self) -> None:
        result = report(income(binding((1,), replace(INCOME, module=SurveyModule.ADULT))), variables=())
        self.assertIn(
            (None, 'adult.hhincome holds person records, but the concept is a household concept'),
            messages(result.errors),
        )
        person = report(marital(binding((1,), replace(ADULT, module=SurveyModule.HOUSEHOLD_QUESTIONNAIRE))))
        self.assertIn(
            (None, 'household_questionnaire.a_marstt holds household records, but the concept is a person concept'),
            messages(person.errors),
        )

    def test_column_in_unbound_wave_is_a_warning(self) -> None:
        result = report(marital(binding((1,), ADULT)), variables=(entry(1, ADULT), entry(2, ADULT)))
        self.assertEqual(result.errors, ())
        self.assertEqual(
            messages(result.warnings), [(2, 'adult.a_marstt exists in wave 2, which the concept does not bind')]
        )
        self.assertEqual(result.warnings[0].severity, Severity.WARNING)

    def test_numeric_concepts_do_not_require_codes_to_be_mapped(self) -> None:
        result = report(
            income(binding((1,), INCOME, minimum=0.0)),
            variables=(entry(1, INCOME, {-9: "Don't know", 1: 'Scale point 1'}),),
        )
        self.assertEqual((result.errors, result.warnings), ((), ()))

    def test_duplicate_keys_and_waves_are_errors(self) -> None:
        concept = marital(binding((1,), ADULT), binding((1,), ADULT))
        result = report(concept, concept, variables=(entry(1, ADULT),))
        self.assertIn((1, 'wave is bound more than once'), messages(result.errors))
        self.assertIn((None, 'concept key is defined more than once'), messages(result.errors))


class ModelTests(unittest.TestCase):
    def test_concepts_are_hashable_values(self) -> None:
        first = marital(binding((1,), ADULT))
        second = marital(binding((1,), replace(ADULT, codes=FrozenMap({4: 'divorced_separated', 1: 'married'}))))
        self.assertEqual(first, second)
        self.assertEqual(hash(first), hash(second))
        self.assertEqual(len({first, second, income()}), 2)

    def test_frozen_map_is_a_read_only_mapping(self) -> None:
        codes = FrozenMap({1: 'married'})
        self.assertEqual((codes[1], len(codes), list(codes), dict(codes)), ('married', 1, [1], {1: 'married'}))
        self.assertEqual(codes, {1: 'married'})
        self.assertNotEqual(codes, FrozenMap({1: 'other'}))
        with self.assertRaises(TypeError):
            codes[2] = 'other'

    def test_survey_modules_know_their_entity(self) -> None:
        household = {module for module in SurveyModule if module.entity is Entity.HOUSEHOLD}
        self.assertEqual(household, {SurveyModule.HOUSEHOLD_DERIVED, SurveyModule.HOUSEHOLD_QUESTIONNAIRE})


class FacadeTests(unittest.TestCase):
    def test_list_get_and_missing_key(self) -> None:
        concept = marital(binding((1,), ADULT))
        concepts = facade(concept, income())
        self.assertEqual([item.key for item in concepts.list_concepts()], ['marital_status', 'household_income'])
        self.assertIs(concepts.get_concept('marital_status'), concept)
        with self.assertRaises(ConceptNotFound):
            concepts.get_concept('marital')

    def test_validate_requests_only_bound_columns(self) -> None:
        catalogue = FakeCatalogue()
        ConceptsFacade.from_ports(
            concepts=FakeConcepts(marital(binding((1,), ADULT, DERIVED))),
            catalogue=catalogue,
            values=FakeValues(),
            raw=NoRawVariables(),
            user_concepts=MemoryUserConceptStore(),
        ).validate()
        self.assertEqual(
            catalogue.requested,
            {(SurveyModule.ADULT, 'a_marstt'), (SurveyModule.INDIVIDUAL_DERIVED, 'best_marstt')},
        )

    def test_plan_holds_the_wave_binding_in_source_order(self) -> None:
        concepts = facade(income(binding((1, 2), INCOME, minimum=0.0, maximum=9.0)))
        plan = concepts.plan('household_income', 2)
        self.assertEqual(plan, ValuePlan('household_income', 2, Entity.HOUSEHOLD, Kind.MONEY, (INCOME,), 0.0, 9.0))
        uncollected = concepts.plan('household_income', 3)
        self.assertEqual((uncollected.sources, uncollected.minimum, uncollected.maximum), ((), None, None))

    def test_source_variable_is_the_dictionary_entry_for_that_wave(self) -> None:
        concepts = facade(variables=(entry(1, ADULT), entry(2, ADULT, {1: 'Married'})))
        variable = concepts.source_variable(2, ADULT)
        self.assertEqual(variable, SourceVariable(2, SurveyModule.ADULT, 'a_marstt', {1: 'Married'}))
        self.assertIsNone(concepts.source_variable(3, ADULT))

    def test_values_execute_the_plan_and_skip_uncollected_waves(self) -> None:
        values = FakeValues()
        concepts = ConceptsFacade.from_ports(
            concepts=FakeConcepts(marital(binding((1,), DERIVED, ADULT))),
            catalogue=FakeCatalogue(),
            values=values,
            raw=NoRawVariables(),
            user_concepts=MemoryUserConceptStore(),
        )
        (row,) = concepts.values('marital_status', 1, frozenset({1}))
        self.assertEqual((row.state, row.group), ('divorced_separated', 'individual_derived'))
        self.assertEqual(values.plans, [(concepts.plan('marital_status', 1), frozenset({1}))])
        self.assertEqual(concepts.values('marital_status', 2), ())
        self.assertEqual(len(values.plans), 1)


class StartupCheckTests(unittest.TestCase):
    def test_errors_stop_startup_and_warnings_are_logged(self) -> None:
        with self.assertRaisesRegex(ConceptDefinitionError, 'adult.a_marstt is not in the variable dictionary'):
            check_concepts(facade(marital(binding((1,), ADULT))))
        unbound = facade(marital(binding((1,), ADULT)), variables=(entry(1, ADULT), entry(2, ADULT)))
        with self.assertLogs('explorer.composition', 'WARNING') as logs:
            check_concepts(unbound)
        self.assertEqual(len(logs.output), 1)
        self.assertIn('exists in wave 2', logs.output[0])


if __name__ == '__main__':
    unittest.main()
