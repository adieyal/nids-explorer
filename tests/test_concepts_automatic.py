"""Automatic concepts: generation from the dictionary, resolution after curated keys, search, and use as filters."""

from collections.abc import Collection
from pathlib import Path
import tempfile
import unittest

from explorer.app import create_app
from explorer.composition import build_concepts, build_rules, connect
from explorer.modules.concepts import (
    Concept,
    ConceptNotFound,
    ConceptsFacade,
    ConceptValue,
    Entity,
    FrozenMap,
    Kind,
    MissingReason,
    Provenance,
    RawVariable,
    SourceVariable,
    State,
    SurveyModule,
    ValuePlan,
)
from tests.user_concepts import MemoryUserConceptStore, temp_store_path

MARITAL = {-9: "Don't Know", -8: 'Refused', -5: 'Not Applicable', -3: 'Missing', 1: 'Married', 4: 'Divorced'}
JSON = {'Accept': 'application/json'}


def variable(wave: int, codes: dict[int, str], label: str = 'Marital status', column: str = 'a_marstt') -> RawVariable:
    return RawVariable(wave, SurveyModule.ADULT, column, label, FrozenMap(codes))


class FakeConcepts:
    def __init__(self, *concepts: Concept) -> None:
        self.concepts = concepts

    def all(self) -> tuple[Concept, ...]:
        return self.concepts


class NoCatalogue:
    def variables(self, columns: Collection[tuple[SurveyModule, str]]) -> tuple[SourceVariable, ...]:
        return ()


class NoValues:
    def values(self, plan: ValuePlan, persons: frozenset[int] | None) -> tuple[ConceptValue, ...]:
        return ()


class FakeRawVariables:
    """`observed` maps `(column, wave)` to the distinct values the column holds in that wave; read largest first."""

    def __init__(self, entries: tuple[RawVariable, ...], observed: dict[tuple[str, int], tuple[float, ...]]) -> None:
        self.entries = entries
        self.values = observed
        self.requests: list[tuple[str, int, int]] = []

    def variables(self) -> tuple[RawVariable, ...]:
        return self.entries

    def observed(self, module: SurveyModule, column: str, wave: int, limit: int) -> tuple[float, ...]:
        self.requests.append((column, wave, limit))
        return tuple(sorted(self.values[(column, wave)], reverse=True))[:limit]


def facade(raw: FakeRawVariables, *curated: Concept) -> ConceptsFacade:
    return ConceptsFacade.from_ports(
        concepts=FakeConcepts(*curated),
        catalogue=NoCatalogue(),
        values=NoValues(),
        raw=raw,
        user_concepts=MemoryUserConceptStore(),
    )


def automatic(entries: tuple[RawVariable, ...], observed: dict[tuple[str, int], tuple[float, ...]]) -> Concept:
    return facade(FakeRawVariables(entries, observed)).get_concept(entries[0].key)


class GenerationTests(unittest.TestCase):
    def test_a_fully_labelled_column_is_a_category_keyed_by_source_code(self) -> None:
        concept = automatic(
            (variable(1, MARITAL), variable(2, MARITAL, 'Marital status?')),
            {('a_marstt', 1): (1.0, 4.0, -3.0), ('a_marstt', 2): (1.0,)},
        )
        self.assertEqual(
            (concept.key, concept.title, concept.entity, concept.kind, concept.provenance),
            ('adult.a_marstt', 'Marital status?', Entity.PERSON, Kind.CATEGORY, Provenance.AUTOMATIC),
        )
        self.assertEqual(concept.states, (State('1', 'Married'), State('4', 'Divorced')))
        self.assertEqual([binding.waves for binding in concept.bindings], [(1,), (2,)])
        (source,) = concept.bindings[0].sources
        self.assertEqual((source.module, source.column, source.group), (SurveyModule.ADULT, 'a_marstt', 'adult'))
        self.assertEqual(source.missing, frozenset({-9, -8, -5, -3}))
        self.assertEqual(dict(source.codes), {1: '1', 4: '4'})
        self.assertEqual(concept.note, 'Not harmonised: labels may differ across waves.')

    def test_an_unlabelled_or_fractional_observed_value_makes_a_number(self) -> None:
        for odd in (7.0, 1.5):
            with self.subTest(odd=odd):
                concept = automatic((variable(1, MARITAL),), {('a_marstt', 1): (1.0, odd)})
                self.assertEqual((concept.kind, concept.states), (Kind.NUMBER, ()))
                self.assertEqual(dict(concept.bindings[0].sources[0].codes), {})
                self.assertEqual(concept.bindings[0].sources[0].missing, frozenset({-9, -8, -5, -3}))

    def test_unlabelled_negative_values_are_missing_codes_not_a_reason_for_a_number(self) -> None:
        concept = automatic(
            (variable(1, MARITAL), variable(2, MARITAL)), {('a_marstt', 1): (1.0, -7.0), ('a_marstt', 2): (4.0,)}
        )
        self.assertEqual(concept.kind, Kind.CATEGORY)
        first, second = (binding.sources[0] for binding in concept.bindings)
        self.assertEqual(first.missing, frozenset({-9, -8, -5, -3, -7}))
        self.assertEqual(second.missing, frozenset({-9, -8, -5, -3}))
        self.assertEqual(dict(first.codes), {1: '1', 4: '4'})

    def test_a_number_keeps_its_negative_values(self) -> None:
        concept = automatic((variable(1, MARITAL),), {('a_marstt', 1): (1.0, 7.0, -7.0)})
        self.assertEqual(concept.kind, Kind.NUMBER)
        self.assertEqual(concept.bindings[0].sources[0].missing, frozenset({-9, -8, -5, -3}))

    def test_an_unlabelled_positive_value_is_found_behind_many_negative_ones(self) -> None:
        codes = {1: 'Yes', 2: 'No'}
        raw = FakeRawVariables((variable(1, codes),), {('a_marstt', 1): (-9.0, -8.0, -7.0, 1.0, 2.0, 5.0)})
        self.assertEqual(facade(raw).get_concept('adult.a_marstt').kind, Kind.NUMBER)

    def test_a_column_labelling_only_missing_codes_is_a_number_without_reading_values(self) -> None:
        raw = FakeRawVariables(
            (variable(1, {-3: 'Missing'}, 'Income', 'a_inc'), variable(2, {}, 'Income', 'a_inc')), {}
        )
        concept = facade(raw).get_concept('adult.a_inc')
        self.assertEqual(concept.kind, Kind.NUMBER)
        self.assertEqual(raw.requests, [])

    def test_values_are_read_up_to_one_more_than_the_labels(self) -> None:
        raw = FakeRawVariables((variable(1, MARITAL),), {('a_marstt', 1): (1.0, 4.0)})
        facade(raw).get_concept('adult.a_marstt')
        self.assertEqual(raw.requests, [('a_marstt', 1, len(MARITAL) + 1)])

    def test_states_take_the_latest_label_and_the_note_names_waves_that_differ(self) -> None:
        concept = automatic(
            (
                variable(1, {1: 'Married', 4: 'Divorced/Seperated'}),
                variable(2, {1: 'Married', 4: 'Divorced or separated', 5: 'Never married'}),
                variable(3, {1: 'Married', 4: 'Divorced/Seperated'}),
            ),
            {('a_marstt', 1): (1.0,), ('a_marstt', 2): (5.0,), ('a_marstt', 3): (4.0,)},
        )
        self.assertEqual(
            concept.states, (State('1', 'Married'), State('4', 'Divorced/Seperated'), State('5', 'Never married'))
        )
        self.assertEqual(
            concept.note,
            'Not harmonised: labels may differ across waves. Labels differ by wave. '
            "Code 4: 'Divorced/Seperated' (waves 1, 3), 'Divorced or separated' (wave 2).",
        )
        self.assertEqual(dict(concept.bindings[0].sources[0].codes), {1: '1', 4: '4'})

    def test_labels_differing_only_in_case_or_spacing_are_not_drift(self) -> None:
        concept = automatic(
            (
                variable(1, {1: 'Married', 4: 'Never  married'}),
                variable(2, {1: 'MARRIED ', 4: 'never married'}),
                variable(3, {1: 'married', 4: 'Never married'}),
            ),
            {('a_marstt', 1): (1.0,), ('a_marstt', 2): (4.0,), ('a_marstt', 3): (4.0,)},
        )
        self.assertEqual(concept.note, 'Not harmonised: labels may differ across waves.')
        self.assertEqual(concept.states, (State('1', 'married'), State('4', 'Never married')))
        drifting = automatic(
            (variable(1, {1: 'Married'}), variable(2, {1: 'married'}), variable(3, {1: 'Wed'})),
            {('a_marstt', 1): (1.0,), ('a_marstt', 2): (1.0,), ('a_marstt', 3): (1.0,)},
        )
        self.assertIn("Code 1: 'married' (waves 1, 2), 'Wed' (wave 3).", drifting.note)


class ResolutionTests(unittest.TestCase):
    def test_curated_keys_resolve_first_then_automatic_then_not_found(self) -> None:
        raw = FakeRawVariables((variable(1, MARITAL),), {('a_marstt', 1): (1.0,)})
        curated = Concept('adult.a_marstt', 'Curated', Entity.PERSON, Kind.NUMBER, '', '', (), ())
        self.assertIs(facade(raw, curated).get_concept('adult.a_marstt'), curated)
        self.assertEqual(raw.requests, [])
        self.assertEqual(facade(raw).get_concept('adult.a_marstt').provenance, Provenance.AUTOMATIC)
        for key in ('adult.a_missing', 'nomodule.a_marstt', 'a_marstt', 'adult.', 'marital_status'):
            with self.subTest(key=key), self.assertRaises(ConceptNotFound):
                facade(raw).get_concept(key)

    def test_plans_and_bound_waves_work_for_automatic_keys(self) -> None:
        concepts = facade(FakeRawVariables((variable(2, MARITAL),), {('a_marstt', 2): (1.0,)}))
        self.assertEqual(concepts.bound_waves('adult.a_marstt'), (2,))
        self.assertEqual(concepts.plan('adult.a_marstt', 2).sources[0].column, 'a_marstt')
        self.assertEqual(concepts.plan('adult.a_marstt', 1).sources, ())

    def test_search_lists_curated_matches_first_and_respects_the_limit(self) -> None:
        raw = FakeRawVariables(
            (
                variable(1, {}, 'Age', 'a_age'),
                variable(1, {}, 'Marital status'),
                variable(1, {}, 'Spouse income', 'a_spinc'),
            ),
            {},
        )
        curated = Concept('marital_status', 'Marital status', Entity.PERSON, Kind.NUMBER, '', '', (), ())
        found = facade(raw, curated).search('MARITAL', 10)
        self.assertEqual(
            [(item.key, item.provenance) for item in found],
            [
                ('marital_status', Provenance.CURATED),
                ('adult.a_marstt', Provenance.AUTOMATIC),
            ],
        )
        self.assertEqual([item.key for item in facade(raw, curated).search('a_', 2)], ['adult.a_age', 'adult.a_marstt'])
        self.assertEqual(found[1].waves, (1,))


class RealDictionaryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection, temp_store_path())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def test_marital_status_is_a_category_with_missing_codes_and_label_drift(self) -> None:
        concept = self.concepts.get_concept('adult.a_marstt')
        self.assertEqual(concept.kind, Kind.CATEGORY)
        self.assertEqual([state.key for state in concept.states], ['1', '2', '3', '4', '5'])
        self.assertEqual(concept.states[3].label, 'Divorced or separated')
        self.assertEqual(self.concepts.bound_waves('adult.a_marstt'), (1, 2, 3))
        for binding in concept.bindings:
            self.assertEqual(binding.sources[0].missing, frozenset({-9, -8, -5, -3}))
        self.assertIn("Code 4: 'Divorced/Seperated' (wave 1), 'Divorced or separated' (waves 2, 3).", concept.note)

    def test_household_income_labels_no_answer_and_is_a_number(self) -> None:
        concept = self.concepts.get_concept('household_derived.hhincome')
        self.assertEqual((concept.kind, concept.entity), (Kind.NUMBER, Entity.HOUSEHOLD))
        self.assertEqual(self.concepts.bound_waves('household_derived.hhincome'), (1, 2, 3, 4))

    def test_gender_is_a_category_whose_unlabelled_wave_4_code_is_missing(self) -> None:
        concept = self.concepts.get_concept('individual_derived.best_gen')
        self.assertEqual(concept.kind, Kind.CATEGORY)
        source = concept.bindings[3].sources[0]
        labels = self.concepts.source_variable(4, source)
        assert labels is not None
        self.assertNotIn(-9, labels.codes)
        self.assertIn(-9, source.missing)
        stray = [value for value in self.concepts.values('individual_derived.best_gen', 4) if value.value == -9]
        self.assertEqual(len(stray), 15)
        self.assertEqual({value.missing_reason for value in stray}, {MissingReason.MISSING_CODE})
        held = self.connection.execute(
            'SELECT count(*) FROM individual_derived WHERE wave = 4 AND best_gen = -9'
        ).fetchone()
        self.assertEqual(held, (15,))

    def test_text_columns_have_no_automatic_concept(self) -> None:
        with self.assertRaises(ConceptNotFound):
            self.concepts.get_concept('adult.a_lng_o')

    def test_the_link_file_is_bound_in_the_wave_each_variable_describes(self) -> None:
        self.assertEqual(self.concepts.bound_waves('link.ind_outcome'), (1, 2, 3, 4))

    def test_values_and_rules_read_an_automatic_concept(self) -> None:
        values = self.concepts.values('adult.a_marstt', 2)
        married = {value.id for value in values if value.state == '1'}
        rows = self.connection.execute('SELECT pid FROM adult WHERE wave = 2 AND a_marstt = 1').fetchall()
        self.assertEqual(married, {pid for (pid,) in rows})
        rules = build_rules(self.connection, self.concepts)
        predicate = rules.parse_filters(['adult.a_marstt:1,4@2', 'individual_derived.best_age_yrs:30..<40@2'])
        assert predicate is not None
        self.assertEqual(rules.validate(predicate).errors, ())
        expected = self.connection.execute("""
            SELECT p.pid FROM person_wave p
            JOIN adult a ON a.pid = p.pid AND a.wave = 2
            JOIN individual_derived i ON i.pid = p.pid AND i.wave = 2
            WHERE p.wave = 3 AND a.a_marstt IN (1, 4) AND i.best_age_yrs >= 30 AND i.best_age_yrs < 40
            ORDER BY p.pid""").fetchall()
        self.assertEqual(rules.matching_people(predicate, 3), tuple(pid for (pid,) in expected))
        unknown = rules.parse_filters(['adult.a_marstt:9'])
        assert unknown is not None
        self.assertEqual(
            [issue.message for issue in rules.validate(unknown).errors], ["adult.a_marstt has no state '9'"]
        )


class ConceptEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.app = create_app(Path(cls.directory.name) / 'cohorts.sqlite')
        cls.client = cls.app.test_client()
        manifest = cls.client.get('/metadata').get_json()
        cls.metadata = cls.client.get(manifest['url']).get_json()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def test_search_returns_slim_entries_curated_first(self) -> None:
        response = self.client.get('/concepts/search?q=marital&limit=4')
        self.assertEqual(response.status_code, 200)
        found = response.get_json()
        self.assertEqual(len(found), 4)
        self.assertEqual(
            found[0],
            {
                'key': 'marital_status',
                'title': 'Marital status',
                'entity': 'person',
                'kind': 'category',
                'provenance': 'curated',
                'waves': [1, 2, 3, 4],
            },
        )
        self.assertEqual({entry['provenance'] for entry in found[1:]}, {'automatic'})
        self.assertIn('adult.a_marstt', [entry['key'] for entry in found])
        self.assertEqual(self.client.get('/concepts/search?q=marital&limit=101').status_code, 400)
        self.assertEqual(self.client.get('/concepts/search?q=marital&limit=0').status_code, 400)

    def test_detail_has_the_catalogue_shape_plus_provenance_for_any_key(self) -> None:
        curated = self.client.get('/concepts/marital_status').get_json()
        (entry,) = (concept for concept in self.metadata['concepts'] if concept['key'] == 'marital_status')
        # docs/design/phase5.md §8.2 adds the definition text, the status and the issues to the detail
        self.assertEqual(curated, {**entry, 'provenance': 'curated', 'definition': None, 'status': 'ok', 'issues': []})
        automatic = self.client.get('/concepts/adult.a_marstt').get_json()
        self.assertEqual(set(automatic), {*entry, 'provenance', 'definition', 'status', 'issues'})
        self.assertEqual(
            (automatic['provenance'], automatic['kind'], automatic['waves']), ('automatic', 'category', [1, 2, 3])
        )
        self.assertEqual(automatic['bindings'][0]['sources'][0]['codes']['4'], '4')
        missing = self.client.get('/concepts/adult.nope')
        self.assertEqual((missing.status_code, missing.get_json()['error']['status']), (404, 404))

    def test_the_catalogue_stays_curated(self) -> None:
        self.assertEqual(len(self.metadata['concepts']), 39)
        self.assertNotIn('provenance', self.metadata['concepts'][0])
        self.assertFalse(any('.' in concept['key'] for concept in self.metadata['concepts']))

    def test_coverage_works_for_an_automatic_key(self) -> None:
        response = self.client.get('/concepts/adult.a_marstt/coverage')
        self.assertEqual(response.status_code, 200)
        waves = response.get_json()['waves']
        self.assertEqual([wave['wave'] for wave in waves], [1, 2, 3])
        connection = connect()
        self.addCleanup(connection.close)
        counts = dict(connection.execute('SELECT a_marstt, count(*) FROM adult WHERE wave = 2 GROUP BY 1').fetchall())
        self.assertEqual(waves[1]['states'], {str(code): counts.get(code, 0) for code in range(1, 6)})
        self.assertEqual(waves[1]['observed'], sum(counts.get(code, 0) for code in range(1, 6)))
        self.assertEqual(self.client.get('/concepts/adult.nope/coverage').status_code, 404)

    def test_overview_filters_accept_automatic_concepts(self) -> None:
        response = self.client.get('/?wave=2&f=adult.a_marstt:1', headers=JSON)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.get_json()['data']['predicate']['filters'], ['adult.a_marstt:1'])


if __name__ == '__main__':
    unittest.main()
