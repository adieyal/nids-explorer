"""Concept adapters: the variable dictionary, value plans executed as SQL, and the TOML definition loader."""

from dataclasses import replace
import json
import unittest

from explorer.composition import build_concepts, connect
from explorer.modules.concepts import (
    ConceptDefinitionError,
    Entity,
    FrozenMap,
    Kind,
    MissingReason,
    Source,
    SurveyModule,
    ValuePlan,
)
from explorer.persistence.duckdb.concepts.values import DuckDbConceptValues
from explorer.persistence.duckdb.concepts.variable_catalogue import DuckDbVariableCatalogue
from explorer.persistence.files.concepts import parse_concepts
from tests.user_concepts import temp_store_path


class VariableCatalogueTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = connect()
        self.catalogue = DuckDbVariableCatalogue(self.connection)

    def tearDown(self) -> None:
        self.connection.close()

    def test_returns_every_wave_of_requested_columns_with_integer_codes(self) -> None:
        variables = self.catalogue.variables({('adult', 'a_marstt'), ('individual_derived', 'best_marstt')})
        self.assertEqual(
            [(item.wave, item.module, item.column) for item in variables],
            [
                (1, 'adult', 'a_marstt'),
                (2, 'adult', 'a_marstt'),
                (3, 'adult', 'a_marstt'),
                (4, 'individual_derived', 'best_marstt'),
            ],
        )
        labels = self.connection.execute("""SELECT value_labels FROM variable_dictionary
            WHERE wave=4 AND module='individual_derived' AND variable='best_marstt' """).fetchone()[0]
        self.assertEqual(variables[3].codes, {int(code): label for code, label in json.loads(labels).items()})
        self.assertEqual(variables[3].codes[4], 'Divorced or Seperated')

    def test_link_file_entries_carry_the_wave_they_describe(self) -> None:
        variables = self.catalogue.variables({(SurveyModule.LINK, 'ind_outcome')})
        self.assertEqual([(item.wave, item.module) for item in variables], [(wave, 'link') for wave in range(1, 5)])
        self.assertNotIn(10, variables[1].codes)
        self.assertEqual(variables[1].codes[9], 'Deceased previous wave')
        self.assertEqual(variables[3].codes[10], 'Not co-resident with any CSMs')

    def test_module_and_column_must_match_together(self) -> None:
        self.assertEqual(self.catalogue.variables({('child', 'a_marstt'), ('adult', 'no_such_column')}), ())
        self.assertEqual(self.catalogue.variables(set()), ())


def plan_source(module: SurveyModule, column: str, **changes: object) -> Source:
    base = Source(module, column, str(module), frozenset({-9, -8, -5, -3}), FrozenMap(), FrozenMap())
    return replace(base, **changes)


class ConceptValuesTests(unittest.TestCase):
    """The SQL relation follows the plan's semantics on known survey records."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection, temp_store_path())
        cls.values = DuckDbConceptValues(cls.connection)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def scalar(self, sql: str, parameters: list[object] | None = None) -> object:
        row = self.connection.execute(sql, parameters or []).fetchone()
        assert row is not None
        return row[0]

    def test_first_source_with_a_record_wins_and_sets_the_group(self) -> None:
        rows = {row.id: row for row in self.concepts.values('perceived_health', 4)}
        adults = self.scalar('SELECT count(*) FROM adult WHERE wave = 4')
        children = self.scalar('SELECT count(*) FROM child WHERE wave = 4')
        self.assertEqual(len(rows), adults + children)
        self.assertEqual((rows[314585].group, rows[760135].group), ('adult', 'child'))
        self.assertEqual(rows[760135].source.column, 'c_hldes')
        expected = self.scalar('SELECT c_hldes FROM child WHERE wave = 4 AND pid = 760135')
        self.assertEqual(rows[760135].value, expected)

    def test_earlier_sources_shadow_later_ones_for_the_same_person(self) -> None:
        plan = ValuePlan(
            'test',
            2,
            Entity.PERSON,
            Kind.NUMBER,
            (plan_source(SurveyModule.ADULT, 'a_em1hrs'), plan_source(SurveyModule.INDIVIDUAL_DERIVED, 'fwag')),
            None,
            None,
        )
        rows = self.values.values(plan, None)
        self.assertEqual(len(rows), self.scalar('SELECT count(*) FROM individual_derived WHERE wave = 2'))
        groups = {row.group for row in rows if row.id == 314585}
        self.assertEqual(groups, {'adult'})
        derived_only = self.scalar(
            'SELECT count(*) FROM individual_derived i ANTI JOIN adult a USING (wave, pid) WHERE i.wave = 2'
        )
        self.assertEqual(sum(row.group == 'individual_derived' for row in rows), derived_only)

    def test_link_file_values_are_read_from_its_long_per_wave_table(self) -> None:
        counts: dict[str | None, int] = {}
        for row in self.concepts.values('interview_outcome', 2):
            counts[row.state] = counts.get(row.state, 0) + 1
        expected = self.connection.execute(
            'SELECT ind_outcome, count(*) FROM link_person_wave WHERE wave = 2 GROUP BY ALL'
        ).fetchall()
        codes = self.concepts.plan('interview_outcome', 2).sources[0].codes
        self.assertEqual(counts, {codes[code]: count for code, count in expected})

    def test_missing_codes_and_blanks_are_missing_with_their_raw_value(self) -> None:
        pid = self.scalar('SELECT min(pid) FROM adult WHERE wave = 2 AND a_marstt = -8')
        (row,) = (row for row in self.concepts.values('marital_status', 2) if row.id == pid)
        self.assertEqual((row.value, row.state, row.missing_reason), (-8.0, None, MissingReason.MISSING_CODE))
        blank = self.scalar('SELECT min(pid) FROM individual_derived WHERE wave = 4 AND best_marstt IS NULL')
        (row,) = (row for row in self.concepts.values('marital_status', 4) if row.id == blank)
        self.assertEqual((row.value, row.state, row.missing_reason), (None, None, MissingReason.MISSING_CODE))

    def test_categories_map_codes_to_states_and_flag_unmapped_codes(self) -> None:
        mapped = plan_source(SurveyModule.ADULT, 'a_hldes', codes=FrozenMap({1: 'excellent', 2: 'very_good'}))
        plan = ValuePlan('test', 4, Entity.PERSON, Kind.CATEGORY, (mapped,), None, None)
        counts: dict[tuple[float | None, str | None, MissingReason | None], int] = {}
        for row in self.values.values(plan, None):
            key = (row.value, row.state, row.missing_reason)
            counts[key] = counts.get(key, 0) + 1
        excellent = self.scalar('SELECT count(*) FROM adult WHERE wave = 4 AND a_hldes = 1')
        self.assertEqual(counts[(1.0, 'excellent', None)], excellent)
        fair = self.scalar('SELECT count(*) FROM adult WHERE wave = 4 AND a_hldes = 4')
        self.assertEqual(counts[(4.0, None, MissingReason.UNMAPPED)], fair)

    def test_numbers_outside_the_range_are_out_of_range(self) -> None:
        plan = ValuePlan(
            'test', 4, Entity.PERSON, Kind.NUMBER, (plan_source(SurveyModule.ADULT, 'a_em1hrs'),), 10.0, 40.0
        )
        reasons: dict[MissingReason | None, int] = {}
        for row in self.values.values(plan, None):
            reasons[row.missing_reason] = reasons.get(row.missing_reason, 0) + 1
        outside = self.scalar(
            'SELECT count(*) FROM adult WHERE wave = 4 AND (a_em1hrs BETWEEN 0 AND 9 OR a_em1hrs > 40)'
        )
        inside = self.scalar('SELECT count(*) FROM adult WHERE wave = 4 AND a_em1hrs BETWEEN 10 AND 40')
        self.assertEqual((reasons[MissingReason.OUT_OF_RANGE], reasons[None]), (outside, inside))

    def test_persons_restrict_people_and_their_households(self) -> None:
        people = frozenset({314585, 760135, 1})
        rows = self.concepts.values('perceived_health', 4, people)
        self.assertEqual(sorted(row.id for row in rows), [314585, 760135])
        households = self.concepts.values('household_income', 4, people)
        expected = self.connection.execute(
            """SELECT DISTINCT h.hhid FROM household_derived h JOIN person_wave p USING (wave, hhid)
               WHERE h.wave = 4 AND p.pid IN (314585, 760135, 1) ORDER BY h.hhid"""
        ).fetchall()
        self.assertEqual([row.id for row in households], [hhid for (hhid,) in expected])
        self.assertEqual(self.concepts.values('perceived_health', 4, frozenset()), ())

    def test_uncollected_waves_have_no_values(self) -> None:
        self.assertEqual(self.concepts.values('net_worth', 1), ())
        plan = self.concepts.plan('net_worth', 1)
        self.assertEqual(self.values.values(plan, None), ())


MINIMAL = {
    'concept': [
        {
            'key': 'household_income',
            'title': 'Monthly household income',
            'entity': 'household',
            'kind': 'money',
            'binding': [
                {
                    'waves': [1],
                    'source': [
                        {
                            'module': 'household_derived',
                            'column': 'hhincome',
                            'group': 'household_derived',
                            'missing': [-9],
                        }
                    ],
                    'min': 0,
                }
            ],
        }
    ]
}


def with_changes(
    concept: dict[str, object] | None = None,
    binding: dict[str, object] | None = None,
    source: dict[str, object] | None = None,
) -> dict:
    """MINIMAL with keys replaced; a None value removes the key."""

    def merged(base: dict, changes: dict[str, object] | None) -> dict:
        return {key: value for key, value in {**base, **(changes or {})}.items() if value is not None}

    original = MINIMAL['concept'][0]
    entry = merged(original, concept)
    entry['binding'] = [merged(original['binding'][0], binding)]
    if 'source' in entry['binding'][0] and (binding or {}).get('source') is None:
        entry['binding'][0]['source'] = [merged(original['binding'][0]['source'][0], source)]
    return {'concept': [entry]}


class TomlLoaderTests(unittest.TestCase):
    def test_parses_a_minimal_numeric_concept(self) -> None:
        (concept,) = parse_concepts(MINIMAL)
        self.assertEqual((concept.kind, concept.unit, concept.states), (Kind.MONEY, '', ()))
        self.assertEqual(concept.bindings[0].minimum, 0.0)
        self.assertIsNone(concept.bindings[0].maximum)
        (source,) = concept.bindings[0].sources
        self.assertEqual(
            (source.module, source.missing, dict(source.codes)), (SurveyModule.HOUSEHOLD_DERIVED, {-9}, {})
        )
        self.assertIsInstance(hash(concept), int)

    def test_each_source_has_its_own_integer_keyed_codes(self) -> None:
        child = {
            'module': 'child',
            'column': 'c_hldes',
            'group': 'child',
            'missing': [-9],
            'codes': {'1': 'yes', '9': 'yes'},
        }
        document = with_changes(
            {'kind': 'category', 'entity': 'person', 'states': [{'key': 'yes', 'label': 'Yes'}]},
            {'min': None},
            {
                'module': 'adult',
                'column': 'a_hldes',
                'group': 'adult',
                'codes': {'1': 'yes'},
                'dropped': {'-2': 'Not asked'},
            },
        )
        document['concept'][0]['binding'][0]['source'].append(child)
        adult, child_source = parse_concepts(document)[0].bindings[0].sources
        self.assertEqual((dict(adult.codes), dict(adult.dropped)), ({1: 'yes'}, {-2: 'Not asked'}))
        self.assertEqual((dict(child_source.codes), dict(child_source.dropped)), ({1: 'yes', 9: 'yes'}, {}))

    def test_parses_bucket_edges(self) -> None:
        self.assertEqual(parse_concepts(MINIMAL)[0].buckets, ())
        (concept,) = parse_concepts(with_changes({'buckets': [0, 2000.5]}))
        self.assertEqual(concept.buckets, (0.0, 2000.5))

    def test_rejects_malformed_definitions(self) -> None:
        category = {'kind': 'category', 'states': []}
        cases = {
            'unknown keys': with_changes({'colour': 'red'}),
            'is not one of': with_changes({'kind': 'text'}),
            "module 'roster' is not one of": with_changes(source={'module': 'roster'}),
            "'title' must not be empty": with_changes({'title': ''}),
            'only category concepts map codes': with_changes(source={'codes': {'1': 'yes'}}),
            'category concepts have no range': with_changes(category, source={'codes': {}}),
            "code 'x' is not an integer": with_changes(category, {'min': None}, {'codes': {'x': 'yes'}}),
            'must not be empty': with_changes(binding={'source': []}),
            "'missing' is required": with_changes(source={'missing': None}),
            "binding: unknown keys \\['missing'\\]": with_changes(binding={'missing': [-9]}),
            "'-2' must not be empty": with_changes(category, {'min': None}, {'codes': {}, 'dropped': {'-2': ''}}),
            "'states' is required": with_changes({'kind': 'category'}, {'min': None}, {'codes': {}}),
            "buckets: 'x' is not a number": with_changes({'buckets': [0, 'x']}),
            'buckets: expected a list': with_changes({'buckets': 5}),
        }
        for message, document in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ConceptDefinitionError, message):
                parse_concepts(document)


if __name__ == '__main__':
    unittest.main()
