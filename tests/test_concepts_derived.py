"""Derived and user concepts in the concepts module, with fake ports (docs/design/phase5.md §5, §11 "concepts
application")."""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path
import unittest

from explorer.modules.concepts import (
    Binding,
    Concept,
    ConceptConflict,
    ConceptDefinitionError,
    ConceptInUse,
    ConceptInvalid,
    ConceptNotFound,
    ConceptsFacade,
    ConceptValue,
    Entity,
    FrozenMap,
    InvalidConceptRequest,
    Kind,
    Provenance,
    RawVariable,
    Source,
    SourceVariable,
    State,
    Status,
    StoredConcept,
    SurveyModule,
    ValuePlan,
)
from explorer.modules.language import Exists, Flag, Formula, Span, definition_to_document, parse_definition
from explorer.modules.rules import RulesFacade
from explorer.persistence.files.concepts import TomlConceptRepository, parse_concepts
from tests.user_concepts import MemoryUserConceptStore

CONCEPTS_FILE = Path(__file__).resolve().parents[1] / 'explorer/concepts.toml'
ALL_WAVES = (1, 2, 3, 4)


def source(module: SurveyModule, column: str, codes: dict[int, str] | None = None) -> Source:
    return Source(module, column, str(module), frozenset({-9}), FrozenMap(codes or {}), FrozenMap())


def concept(
    key: str,
    entity: Entity,
    kind: Kind,
    unit: str = '',
    waves: tuple[int, ...] = ALL_WAVES,
    states: tuple[str, ...] = (),
) -> Concept:
    module = SurveyModule.HOUSEHOLD_DERIVED if entity is Entity.HOUSEHOLD else SurveyModule.INDIVIDUAL_DERIVED
    codes = {index: state for index, state in enumerate(states, start=1)}
    binding = Binding(waves, (source(module, key, codes),), None, None)
    return Concept(key, key.replace('_', ' '), entity, kind, unit, '', tuple(State(s, s) for s in states), (binding,))


AGE = concept('age', Entity.PERSON, Kind.NUMBER, 'years')
INCOME = concept('household_income', Entity.HOUSEHOLD, Kind.MONEY, 'per month', (1, 3, 4))
RESIDENTS = concept('household_residents', Entity.HOUSEHOLD, Kind.NUMBER, 'residents')
MARITAL = concept(
    'marital_status', Entity.PERSON, Kind.CATEGORY, states=('married', 'living_with_partner', 'never_married')
)
CURATED = (AGE, INCOME, RESIDENTS, MARITAL)


class FakeConcepts:
    def __init__(self, *concepts: Concept) -> None:
        self.concepts = concepts

    def all(self) -> tuple[Concept, ...]:
        return self.concepts


class EmptyCatalogue:
    """Derived concepts have no sources; the dictionary checks of concepts read from sources are not under test."""

    def variables(self, columns: Collection[tuple[SurveyModule, str]]) -> tuple[SourceVariable, ...]:
        return ()


class NoValues:
    def values(self, plan: ValuePlan, persons: frozenset[int] | None) -> tuple[ConceptValue, ...]:
        raise AssertionError('no values are read')


class FakeRaw:
    """One automatic number column, `adult.a_hours`, in wave 1."""

    def variables(self) -> tuple[RawVariable, ...]:
        return (RawVariable(1, SurveyModule.ADULT, 'a_hours', 'Hours worked', FrozenMap()),)

    def observed(self, module: SurveyModule, column: str, wave: int, limit: int) -> tuple[float, ...]:
        raise AssertionError('no column is observed')


class SpyStore(MemoryUserConceptStore):
    def __init__(self, *concepts: StoredConcept) -> None:
        super().__init__(*concepts)
        self.looked_up: list[str] = []

    def get(self, key: str) -> StoredConcept | None:
        self.looked_up.append(key)
        return super().get(key)


def stored(key: str, text: str, title: str = 'A concept') -> StoredConcept:
    document = definition_to_document(parse_definition(text).definition)
    return StoredConcept(key, title, None, '', document, '2026-11-14T00:00:00', '2026-11-14T00:00:00')


def facade(*curated: Concept, store: MemoryUserConceptStore | None = None) -> ConceptsFacade:
    return ConceptsFacade.from_ports(
        concepts=FakeConcepts(*(curated or CURATED)),
        catalogue=EmptyCatalogue(),
        values=NoValues(),
        raw=FakeRaw(),
        user_concepts=MemoryUserConceptStore() if store is None else store,
    )


class ResolutionTests(unittest.TestCase):
    def test_curated_then_user_then_automatic(self) -> None:
        store = SpyStore(stored('my.per_head', 'household_income / household_residents'))
        concepts = facade(store=store)
        self.assertIs(concepts.get_concept('age'), AGE)
        self.assertEqual(concepts.get_concept('adult.a_hours').provenance, Provenance.AUTOMATIC)
        self.assertEqual(store.looked_up, [], 'only my. keys reach the user store')
        user = concepts.get_concept('my.per_head')
        self.assertEqual(store.looked_up, ['my.per_head'])
        self.assertEqual(
            (user.provenance, user.kind, user.entity, user.unit, user.bindings),
            (Provenance.USER, Kind.MONEY, Entity.HOUSEHOLD, 'per month / residents', ()),
        )
        self.assertEqual(concepts.bound_waves('my.per_head'), (1, 3, 4))
        with self.assertRaises(ConceptNotFound):
            concepts.get_concept('my.nothing')
        with self.assertRaises(ConceptNotFound):
            concepts.get_concept('nothing')

    def test_revision_is_the_store_revision(self) -> None:
        store = MemoryUserConceptStore()
        concepts = facade(store=store)
        before = concepts.revision()
        concepts.create_concept('my.older', 'Older', 'age >= 65', None, '')
        self.assertNotEqual(concepts.revision(), before)

    def test_search_lists_valid_user_concepts_after_curated_ones(self) -> None:
        store = MemoryUserConceptStore(
            stored('my.age_band', 'bins age: young = ..<30 old = 30..'), stored('my.broken_age', 'gone_age + age')
        )
        found = [summary.key for summary in facade(store=store).search('age', 10)]
        self.assertEqual(found, ['age', 'my.age_band'])

    def test_a_derived_concept_states_come_from_its_definition(self) -> None:
        store = MemoryUserConceptStore(
            stored('my.partnered', 'recode marital_status:\n  yes "Partnered" = {married, living_with_partner}\n'
                   '  no = {never_married}'),
            stored('my.teen', 'age in 13..19'),
        )  # fmt: skip
        concepts = facade(store=store)
        self.assertEqual(concepts.get_concept('my.partnered').states, (State('yes', 'Partnered'), State('no', 'no')))
        self.assertEqual(concepts.get_concept('my.teen').states, (State('yes', 'yes'), State('no', 'no')))


class PlanTests(unittest.TestCase):
    def test_a_formula_plan_derives_from_its_input_plans_in_its_waves_only(self) -> None:
        concepts = facade(store=MemoryUserConceptStore(stored('my.per_head', 'household_income / household_residents')))
        plan = concepts.plan('my.per_head', 3)
        assert plan.derivation is not None
        self.assertTrue(plan.collected)
        self.assertEqual((plan.sources, plan.entity, plan.kind), ((), Entity.HOUSEHOLD, Kind.MONEY))
        self.assertEqual(
            dict(plan.derivation.inputs),
            {('household_income', 3): concepts.plan('household_income', 3),
             ('household_residents', 3): concepts.plan('household_residents', 3)},
        )  # fmt: skip
        uncollected = concepts.plan('my.per_head', 2)
        self.assertFalse(uncollected.collected)
        self.assertIsNone(uncollected.derivation)

    def test_a_flag_plan_holds_its_predicate_ground_for_the_wave(self) -> None:
        concepts = facade(
            store=MemoryUserConceptStore(stored('my.ever_married', 'exists wave a: marital_status@a = married'))
        )
        plan = concepts.plan('my.ever_married', 2)
        assert plan.derivation is not None
        definition = plan.derivation.definition
        assert isinstance(definition, Flag)
        self.assertNotIsInstance(definition.predicate, Exists)
        self.assertEqual(set(plan.derivation.inputs), {('marital_status', wave) for wave in ALL_WAVES})

    def test_a_derived_input_brings_its_own_derivation(self) -> None:
        store = MemoryUserConceptStore(
            stored('my.per_head', 'household_income / household_residents'),
            stored('my.per_head_k', 'my.per_head / 1000'),
        )
        plan = facade(store=store).plan('my.per_head_k', 1)
        assert plan.derivation is not None
        inner = plan.derivation.inputs[('my.per_head', 1)]
        self.assertIsNotNone(inner.derivation)


class CheckDefinitionTests(unittest.TestCase):
    def test_a_valid_definition_reports_what_it_yields(self) -> None:
        check = facade().check_definition('household_income/household_residents')
        self.assertEqual(check.errors, ())
        self.assertEqual(check.readable, 'household_income / household_residents')
        self.assertIsInstance(check.definition, Formula)
        self.assertEqual(
            (check.kind, check.unit, check.entity, check.waves, check.states),
            (Kind.MONEY, 'per month / residents', Entity.HOUSEHOLD, (1, 3, 4), None),
        )

    def test_a_flag_has_yes_and_no_states(self) -> None:
        check = facade().check_definition('age in 13..19')
        self.assertEqual((check.kind, check.states), (Kind.CATEGORY, (State('yes', 'yes'), State('no', 'no'))))

    def test_errors_carry_spans_in_the_text(self) -> None:
        syntax = facade().check_definition('age +')
        self.assertIsNone(syntax.definition)
        (error,) = syntax.errors
        self.assertIsNotNone(error.span)
        unknown = facade().check_definition('age + agee')
        self.assertEqual(unknown.readable, 'age + agee')
        self.assertEqual(
            [(e.message, e.concept, e.span) for e in unknown.errors],
            [("no concept is called 'agee'", 'agee', Span(6, 10))],
        )
        self.assertEqual((unknown.kind, unknown.unit, unknown.waves), (None, None, ()))

    def test_a_definition_has_at_most_4000_characters(self) -> None:
        check = facade().check_definition('age + ' * 700 + 'age')
        self.assertEqual([error.message for error in check.errors], ['A definition has at most 4000 characters.'])

    def test_the_concept_being_edited_may_not_read_itself(self) -> None:
        store = MemoryUserConceptStore(stored('my.a', 'age * 2'), stored('my.b', 'my.a + 1'))
        concepts = facade(store=store)
        direct = concepts.check_definition('my.a + 1', key='my.a')
        self.assertEqual([e.message for e in direct.errors], ['my.a reads itself: my.a → my.a'])
        through = concepts.check_definition('my.b * 2', key='my.a')
        self.assertEqual(
            [e.message for e in through.errors], ['my.b is invalid: my.a reads itself: my.a → my.b → my.a']
        )


class CreateTests(unittest.TestCase):
    def test_create_stores_the_document_and_returns_the_inferred_concept(self) -> None:
        store = MemoryUserConceptStore()
        created = facade(store=store).create_concept(
            'my.per_head', '  Income per resident ', 'household_income / household_residents', None, 'note'
        )
        self.assertEqual(
            (created.key, created.title, created.kind, created.unit, created.note, created.provenance),
            ('my.per_head', 'Income per resident', Kind.MONEY, 'per month / residents', 'note', Provenance.USER),
        )
        saved = store.concepts['my.per_head']
        self.assertEqual((saved.title, saved.unit), ('Income per resident', None))
        self.assertEqual(
            saved.definition,
            definition_to_document(parse_definition('household_income / household_residents').definition),
        )

    def test_a_unit_overrides_the_inferred_one(self) -> None:
        created = facade().create_concept(
            'my.per_head', 'Per head', 'household_income / household_residents', 'rand', ''
        )
        self.assertEqual(created.unit, 'rand')

    def test_keys_and_titles(self) -> None:
        concepts = facade()
        bad_keys = ['per_head', 'my.', 'my.Per', 'my.1x', 'my.per-head', 'your.x', 'my.' + 'a' * 46]
        for key in bad_keys:
            with self.subTest(key=key), self.assertRaises(InvalidConceptRequest):
                concepts.create_concept(key, 'Title', 'age', None, '')
        self.assertEqual(concepts.create_concept('my.' + 'a' * 45, 'Title', 'age', None, '').key, 'my.' + 'a' * 45)
        for title in ['', '   ', 'x' * 81]:
            with self.subTest(title=title), self.assertRaises(InvalidConceptRequest):
                concepts.create_concept('my.t', title, 'age', None, '')
        self.assertEqual(concepts.create_concept('my.t', 'x' * 80, 'age', None, '').title, 'x' * 80)

    def test_a_definition_with_errors_is_refused_with_its_issues(self) -> None:
        with self.assertRaises(InvalidConceptRequest) as caught:
            facade().create_concept('my.x', 'X', 'marital_status + 1', None, '')
        self.assertEqual(
            [issue.message for issue in caught.exception.issues],
            ['marital_status is a category; arithmetic needs numbers'],
        )

    def test_a_taken_key_conflicts(self) -> None:
        concepts = facade()
        concepts.create_concept('my.x', 'X', 'age', None, '')
        with self.assertRaises(ConceptConflict):
            concepts.create_concept('my.x', 'Other', 'age * 2', None, '')


class UpdateTests(unittest.TestCase):
    def test_fields_not_given_are_kept(self) -> None:
        store = MemoryUserConceptStore()
        concepts = facade(store=store)
        concepts.create_concept('my.x', 'X', 'age', 'yrs', 'a note')
        updated = concepts.update_concept('my.x', title='Renamed')
        self.assertEqual((updated.title, updated.unit, updated.note), ('Renamed', 'yrs', 'a note'))
        changed = concepts.update_concept('my.x', definition_text='age in 0..<15')
        self.assertEqual((changed.title, changed.kind), ('Renamed', Kind.CATEGORY))
        self.assertEqual(store.concepts['my.x'].created, '2026-11-14T00:00:01')

    def test_only_user_concepts_can_be_changed(self) -> None:
        concepts = facade()
        with self.assertRaises(InvalidConceptRequest) as caught:
            concepts.update_concept('age', title='Years')
        self.assertEqual(caught.exception.message, 'Only your own concepts can be changed.')
        with self.assertRaises(InvalidConceptRequest):
            concepts.update_concept('adult.a_hours', title='Hours')
        with self.assertRaises(ConceptNotFound):
            concepts.update_concept('nothing', title='Nothing')
        with self.assertRaises(ConceptNotFound):
            concepts.update_concept('my.nothing', title='Nothing')

    def test_an_update_may_not_make_a_cycle(self) -> None:
        store = MemoryUserConceptStore(stored('my.a', 'my.b + 1'), stored('my.b', 'age'))
        with self.assertRaises(InvalidConceptRequest) as caught:
            facade(store=store).update_concept('my.b', definition_text='my.a * 2')
        self.assertEqual(
            [issue.message for issue in caught.exception.issues],
            ['my.a is invalid: my.b reads itself: my.b → my.a → my.b'],
        )

    def test_an_invalid_concept_is_saved_only_with_a_definition_that_fixes_it(self) -> None:
        store = MemoryUserConceptStore(stored('my.x', 'gone + 1'))
        concepts = facade(store=store)
        with self.assertRaises(InvalidConceptRequest):
            concepts.update_concept('my.x', title='Renamed')
        fixed = concepts.update_concept('my.x', title='Renamed', definition_text='age + 1')
        self.assertEqual((fixed.title, fixed.kind), ('Renamed', Kind.NUMBER))


class DeleteTests(unittest.TestCase):
    def test_deletion_is_refused_while_another_user_concept_reads_it(self) -> None:
        store = MemoryUserConceptStore(
            stored('my.a', 'age * 2'), stored('my.b', 'my.a + 1'), stored('my.c', 'my.a > 3')
        )
        concepts = facade(store=store)
        with self.assertRaises(ConceptInUse) as caught:
            concepts.delete_concept('my.a')
        self.assertEqual(caught.exception.dependents, ('my.b', 'my.c'))
        concepts.delete_concept('my.b')
        concepts.delete_concept('my.c')
        concepts.delete_concept('my.a')
        self.assertEqual(store.concepts, {})
        with self.assertRaises(ConceptNotFound):
            concepts.delete_concept('my.a')

    def test_curated_and_automatic_concepts_cannot_be_deleted(self) -> None:
        for key in ('age', 'adult.a_hours'):
            with self.subTest(key=key), self.assertRaises(InvalidConceptRequest):
                facade().delete_concept(key)


class InvalidTests(unittest.TestCase):
    def test_a_concept_whose_input_changed_kind_is_listed_as_invalid(self) -> None:
        store = MemoryUserConceptStore()
        concepts = facade(store=store)
        concepts.create_concept('my.a', 'A', 'age * 2', None, '')
        concepts.create_concept('my.b', 'B', 'my.a + 1', None, 'b note')
        concepts.update_concept('my.a', definition_text='age > 3')
        summaries = {summary.key: summary for summary in concepts.user_concepts()}
        self.assertEqual(summaries['my.a'].status, Status.OK)
        invalid = summaries['my.b']
        self.assertEqual(
            (invalid.status, invalid.kind, invalid.entity, invalid.waves, invalid.definition, invalid.note),
            (Status.INVALID, None, None, (), 'my.a + 1', 'b note'),
        )
        self.assertEqual([issue.message for issue in invalid.issues], ['my.a is a category; arithmetic needs numbers'])
        with self.assertRaises(ConceptInvalid):
            concepts.get_concept('my.b')
        with self.assertRaises(ConceptInvalid):
            concepts.plan('my.b', 1)

    def test_a_concept_whose_input_is_gone_or_invalid_is_invalid(self) -> None:
        store = MemoryUserConceptStore(stored('my.a', 'gone + 1'), stored('my.b', 'my.a * 2'))
        summaries = facade(store=store).user_concepts()
        self.assertEqual([summary.status for summary in summaries], [Status.INVALID, Status.INVALID])
        (gone,) = summaries[0].issues
        self.assertEqual((gone.message, gone.span), ("no concept is called 'gone'", Span(0, 4)))
        self.assertEqual(
            [issue.message for issue in summaries[1].issues], ["my.a is invalid: no concept is called 'gone'"]
        )

    def test_an_unreadable_document_is_invalid_not_an_error(self) -> None:
        unreadable = StoredConcept('my.x', 'X', None, '', '{"kind": "nonsense"}', 'then', 'then')
        (summary,) = facade(store=MemoryUserConceptStore(unreadable)).user_concepts()
        self.assertEqual((summary.status, summary.definition), (Status.INVALID, None))

    def test_a_rule_naming_an_invalid_concept_has_an_error(self) -> None:
        concepts = facade(store=MemoryUserConceptStore(stored('my.a', 'gone + 1')))
        rules = RulesFacade.from_ports(concepts=concepts, people=NoPeople())
        report = rules.validate(rules.parse_rule('my.a > 2 and agee > 3').predicate)
        self.assertEqual(
            [issue.message for issue in report.errors],
            ["my.a is invalid: no concept is called 'gone'", "no concept is called 'agee'"],
        )

    def test_derived_concepts_nest_at_most_four_deep(self) -> None:
        store = MemoryUserConceptStore(
            stored('my.d1', 'age + 1'), stored('my.d2', 'my.d1 + 1'), stored('my.d3', 'my.d2 + 1'),
            stored('my.d4', 'my.d3 + 1'), stored('my.d5', 'my.d4 + 1'),
        )  # fmt: skip
        statuses = {summary.key: summary for summary in facade(store=store).user_concepts()}
        self.assertEqual(statuses['my.d4'].status, Status.OK)
        self.assertEqual(
            [issue.message for issue in statuses['my.d5'].issues],
            ['derived concepts may read other derived concepts at most 4 deep'],
        )


class NoPeople:
    def matching_people(self, *args: object) -> tuple[int, ...]:
        raise AssertionError('no people are selected')


class CuratedDerivedTests(unittest.TestCase):
    def test_the_seed_concepts_load_and_infer_as_stated(self) -> None:
        concepts = ConceptsFacade.from_ports(
            concepts=TomlConceptRepository(CONCEPTS_FILE),
            catalogue=EmptyCatalogue(),
            values=NoValues(),
            raw=FakeRaw(),
            user_concepts=MemoryUserConceptStore(),
        )
        per_capita = concepts.get_concept('income_per_capita')
        self.assertEqual(
            (per_capita.entity, per_capita.kind, per_capita.unit, per_capita.provenance, per_capita.bindings),
            (Entity.HOUSEHOLD, Kind.MONEY, 'per month per resident', Provenance.CURATED, ()),
        )
        ratio = concepts.get_concept('dependency_ratio')
        self.assertEqual((ratio.entity, ratio.kind, ratio.unit), (Entity.HOUSEHOLD, Kind.NUMBER, ''))
        self.assertEqual(concepts.bound_waves('dependency_ratio'), concepts.bound_waves('age'))
        plan = concepts.plan('dependency_ratio', 1)
        assert plan.derivation is not None
        self.assertEqual(set(plan.derivation.inputs), {('age', 1)})
        listed = {item.key: item for item in concepts.list_concepts()}
        self.assertEqual(listed['income_per_capita'], per_capita)

    def test_definition_replaces_bindings_and_states_in_toml(self) -> None:
        entry = {'key': 'teen', 'title': 'Teen', 'entity': 'person', 'kind': 'category', 'definition': 'age in 13..19'}
        (parsed,) = parse_concepts({'concept': [entry]})
        self.assertEqual((parsed.states, parsed.bindings), ((), ()))
        self.assertEqual(parsed.definition, parse_definition('age in 13..19').definition)
        for extra in ({'states': [{'key': 'yes', 'label': 'Yes'}]}, {'binding': []}):
            with self.subTest(extra=extra), self.assertRaises(ConceptDefinitionError):
                parse_concepts({'concept': [{**entry, **extra}]})
        with self.assertRaises(ConceptDefinitionError):
            parse_concepts({'concept': [{**entry, 'definition': 'age in'}]})

    def test_startup_checks_stated_kind_and_entity_against_the_definition(self) -> None:
        def derived(key: str, entity: Entity, kind: Kind, text: str) -> Concept:
            definition = parse_definition(text).definition
            return Concept(key, key, entity, kind, '', '', (), (), definition=definition)

        concepts = facade(
            *CURATED,
            derived('teen', Entity.PERSON, Kind.CATEGORY, 'age in 13..19'),
            derived('wrong_kind', Entity.HOUSEHOLD, Kind.NUMBER, 'household_income / household_residents'),
            derived('wrong_entity', Entity.HOUSEHOLD, Kind.NUMBER, 'age * 2'),
            derived('reads_user', Entity.PERSON, Kind.NUMBER, 'my.x + 1'),
            derived('my.curated', Entity.PERSON, Kind.NUMBER, 'age + 1'),
        )
        base = {item.key for item in CURATED}  # not in the empty dictionary; not under test here
        errors = [(issue.concept, issue.message) for issue in concepts.validate().errors if issue.concept not in base]
        self.assertEqual(
            errors,
            [
                ('wrong_kind', 'wrong_kind states kind number, but its definition gives money'),
                ('wrong_entity', 'wrong_entity states entity household, but its definition gives person'),
                ('reads_user', 'a curated concept cannot read the user concept my.x'),
                ('my.curated', 'only user concepts have keys starting with "my."'),
            ],
        )


if __name__ == '__main__':
    unittest.main()
