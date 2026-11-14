"""Relation concepts, `skip_null` sources and the curated seeds of docs/design/phase6.md §4–§5: loader, validator and
value plans. Counts against the survey are in `test_events_integration.py`."""

from dataclasses import replace
import unittest

from explorer.composition import CONCEPTS_FILE, build_concepts, connect
from explorer.modules.concepts import (
    Binding,
    Concept,
    ConceptDefinitionError,
    Entity,
    FrozenMap,
    Kind,
    Source,
    SourceVariable,
    State,
    SurveyModule,
)
from explorer.modules.concepts.domain.validation import validate
from explorer.modules.domains.domain.definitions import BUILT_IN_DOMAINS, Domain, built_in
from explorer.modules.kinship import Coresidence, Relative
from explorer.persistence.files.concepts import TomlConceptRepository, parse_concepts
from tests.user_concepts import temp_store_path

EVENTS = (
    'event_birth',
    'event_death',
    'event_marriage',
    'event_separation',
    'event_moved_household',
    'event_job_gained',
    'event_job_lost',
    'event_school_entry',
    'event_school_exit',
)
CO_RESIDENCE_STATES = ('co_resident', 'in_other_household', 'absent', 'deceased')


def relation_document(**changes: object) -> dict:
    entry: dict[str, object] = {
        'key': 'mother_coresidence',
        'title': 'Co-residence with mother',
        'entity': 'person',
        'kind': 'category',
        'relation': 'mother',
        'states': [{'key': 'co_resident', 'label': 'Lives with mother'}],
    }
    return {'concept': [{key: value for key, value in {**entry, **changes}.items() if value is not None}]}


def source_document(**changes: object) -> dict:
    source = {
        'module': 'adult',
        'column': 'a_ed14cur',
        'group': 'enrolment',
        'missing': [-9],
        'codes': {'1': 'yes'},
    }
    return {
        'concept': [
            {
                'key': 'currently_enrolled',
                'title': 'Currently enrolled',
                'entity': 'person',
                'kind': 'category',
                'states': [{'key': 'yes', 'label': 'Enrolled'}],
                'binding': [{'waves': [4], 'source': [{**source, **changes}]}],
            }
        ]
    }


class RelationLoaderTests(unittest.TestCase):
    def test_parses_a_relation_concept_without_bindings(self) -> None:
        (concept,) = parse_concepts(relation_document())
        self.assertEqual((concept.relation, concept.bindings, concept.definition), (Relative.MOTHER, (), None))
        self.assertEqual((concept.kind, concept.entity), (Kind.CATEGORY, Entity.PERSON))
        self.assertEqual([state.key for state in concept.states], ['co_resident'])

    def test_rejects_a_relation_concept_that_is_anything_else(self) -> None:
        binding = [{'waves': [1], 'source': []}]
        cases = {
            "a relation concept has no 'binding'": relation_document(binding=binding),
            "a relation concept has no 'definition'": relation_document(definition='age > 1'),
            "a relation concept has no 'unit'": relation_document(unit='people'),
            'a relation concept is a category': relation_document(kind='number', states=None),
            "'states' is required": relation_document(states=None),
            "relation 'sister' is not one of": relation_document(relation='sister'),
        }
        for message, document in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ConceptDefinitionError, message):
                parse_concepts(document)

    def test_skip_null_is_false_unless_set_to_true(self) -> None:
        for document, expected in ((source_document(), False), (source_document(skip_null=True), True)):
            with self.subTest(expected=expected):
                (concept,) = parse_concepts(document)
                self.assertIs(concept.bindings[0].sources[0].skip_null, expected)

    def test_skip_null_must_be_a_boolean(self) -> None:
        with self.assertRaisesRegex(ConceptDefinitionError, 'skip_null must be true or false'):
            parse_concepts(source_document(skip_null='yes'))


def enrolment(*sources: Source, entity: Entity = Entity.PERSON) -> Concept:
    return Concept(
        'currently_enrolled',
        'Currently enrolled',
        entity,
        Kind.CATEGORY,
        '',
        '',
        (State('yes', 'Enrolled'),),
        (Binding((4,), sources, None, None),),
    )


def column(module: SurveyModule, name: str, **changes: object) -> Source:
    base = Source(module, name, 'enrolment', frozenset({-9}), FrozenMap({1: 'yes'}), FrozenMap())
    return replace(base, **changes)


def dictionary(*columns: tuple[SurveyModule, str]) -> list[SourceVariable]:
    return [SourceVariable(4, module, name, {-9: "Don't know", 1: 'Yes'}) for module, name in columns]


class SkipNullValidationTests(unittest.TestCase):
    ADULT_14 = (SurveyModule.ADULT, 'a_ed14cur')
    ADULT_15 = (SurveyModule.ADULT, 'a_ed15cur')
    CHILD_15 = (SurveyModule.CHILD, 'c_ed15cur')

    def errors(self, concept: Concept, *columns: tuple[SurveyModule, str]) -> list[str]:
        return [issue.message for issue in validate([concept], dictionary(*columns))]

    def test_allows_skip_null_when_the_next_source_reads_the_same_module(self) -> None:
        concept = enrolment(column(*self.ADULT_14, skip_null=True), column(*self.ADULT_15))
        self.assertEqual(self.errors(concept, self.ADULT_14, self.ADULT_15), [])

    def test_rejects_skip_null_when_the_next_source_reads_another_module(self) -> None:
        concept = enrolment(column(*self.ADULT_14, skip_null=True), column(*self.CHILD_15))
        self.assertEqual(
            self.errors(concept, self.ADULT_14, self.CHILD_15),
            ['adult.a_ed14cur skips NULL, but the next source reads child, not adult'],
        )

    def test_rejects_skip_null_on_the_last_source(self) -> None:
        concept = enrolment(column(*self.ADULT_15), column(*self.ADULT_14, skip_null=True))
        self.assertEqual(
            self.errors(concept, self.ADULT_14, self.ADULT_15), ['adult.a_ed14cur skips NULL, but no source follows it']
        )

    def test_rejects_a_relation_concept_of_households(self) -> None:
        concept = Concept(
            'mother_coresidence',
            'Co-residence with mother',
            Entity.HOUSEHOLD,
            Kind.CATEGORY,
            '',
            '',
            (State('co_resident', 'Lives with mother'),),
            (),
            relation=Relative.MOTHER,
        )
        self.assertEqual(self.errors(concept), ['a relation concept is a person concept'])


class CuratedSeedTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.concepts = {concept.key: concept for concept in TomlConceptRepository(CONCEPTS_FILE).all()}

    def test_relation_concepts_carry_the_coresidence_states_of_kinship(self) -> None:
        for relative in Relative:
            with self.subTest(relative=relative):
                concept = self.concepts[f'{relative}_coresidence']
                expected = (*CO_RESIDENCE_STATES, 'no_partner') if relative is Relative.PARTNER else CO_RESIDENCE_STATES
                self.assertEqual((concept.relation, tuple(state.key for state in concept.states)), (relative, expected))
                self.assertEqual(set(expected) - {state.value for state in Coresidence}, set())
                self.assertEqual(
                    {state.value for state in Coresidence} - set(expected),
                    set() if relative is Relative.PARTNER else {'no_partner'},
                )

    def test_currently_enrolled_reads_each_wave_in_the_order_of_the_design(self) -> None:
        concept = self.concepts['currently_enrolled']
        self.assertEqual([state.key for state in concept.states], ['yes', 'no'])
        columns = {
            binding.waves[0]: [(source.module.value, source.column, source.skip_null) for source in binding.sources]
            for binding in concept.bindings
        }
        self.assertEqual(sorted(columns), [1, 2, 3, 4])
        self.assertEqual(
            columns[4],
            [
                ('adult', 'a_ed14cur', True),
                ('adult', 'a_ed15cur', False),
                ('child', 'c_ed14cur', True),
                ('child', 'c_ed15cur', False),
                ('proxy', 'p_ed14cur', True),
                ('proxy', 'p_ed15cur', False),
            ],
        )
        for wave in (1, 2, 3):
            self.assertEqual([skip for *_, skip in columns[wave]], [False, False, False])
        groups = {source.group for binding in concept.bindings for source in binding.sources}
        self.assertEqual(groups, {'enrolment'})
        for binding in concept.bindings:
            for source in binding.sources:
                self.assertEqual(dict(source.codes), {1: 'yes', 2: 'no'})

    def test_events_are_flag_concepts_in_the_life_events_domain(self) -> None:
        for key in EVENTS:
            with self.subTest(key):
                concept = self.concepts[key]
                self.assertEqual((concept.kind, concept.entity), (Kind.CATEGORY, Entity.PERSON))
                self.assertIsNotNone(concept.definition)
        self.assertEqual(built_in(Domain.LIFE_EVENTS).concepts, EVENTS)
        self.assertEqual(built_in(Domain.LIFE_EVENTS).title, 'Life events')
        self.assertEqual(
            built_in(Domain.FAMILY).concepts,
            (
                'household_residents',
                'marital_status',
                'mother_coresidence',
                'father_coresidence',
                'partner_coresidence',
            ),
        )
        self.assertLessEqual(
            {key for definition in BUILT_IN_DOMAINS for key in definition.concepts}, set(self.concepts)
        )


class ResolvedRelationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.facade = build_concepts(cls.connection, temp_store_path())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def test_curated_seeds_validate_against_the_real_dictionary(self) -> None:
        report = self.facade.validate()
        self.assertEqual((report.errors, report.warnings), ((), ()))

    def test_relation_concepts_are_collected_in_every_wave_from_the_graph(self) -> None:
        self.assertEqual(self.facade.bound_waves('mother_coresidence'), (1, 2, 3, 4))
        for wave in (1, 2, 3, 4):
            plan = self.facade.plan('partner_coresidence', wave)
            self.assertEqual((plan.relation, plan.sources, plan.derivation), (Relative.PARTNER, (), None))
            self.assertTrue(plan.collected)

    def test_events_read_the_previous_wave_so_wave_one_is_not_collected(self) -> None:
        self.assertEqual(self.facade.bound_waves('event_marriage'), (2, 3, 4))
        self.assertEqual(self.facade.bound_waves('event_death'), (1, 2, 3, 4))
        self.assertEqual(self.facade.bound_waves('event_moved_household'), (2, 3, 4))
        self.assertFalse(self.facade.plan('event_marriage', 1).collected)


if __name__ == '__main__':
    unittest.main()
