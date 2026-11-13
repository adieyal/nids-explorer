"""Concept adapters: the read-only variable dictionary and the TOML definition loader."""

import json
import unittest

import duckdb

from explorer.composition import DATABASE
from explorer.modules.concepts import ConceptDefinitionError, Kind
from explorer.persistence.duckdb.concepts.variable_catalogue import DuckDbVariableCatalogue
from explorer.persistence.files.concepts import parse_concepts


class VariableCatalogueTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = duckdb.connect(str(DATABASE), read_only=True)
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

    def test_module_and_column_must_match_together(self) -> None:
        self.assertEqual(self.catalogue.variables({('child', 'a_marstt'), ('adult', 'no_such_column')}), ())
        self.assertEqual(self.catalogue.variables(set()), ())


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
                    'sources': [{'module': 'household_derived', 'column': 'hhincome', 'group': 'household_derived'}],
                    'missing': [-9],
                    'min': 0,
                }
            ],
        }
    ]
}


def with_changes(concept: dict[str, object] | None = None, binding: dict[str, object] | None = None) -> dict:
    """MINIMAL with keys replaced; a None value removes the key."""
    entry = {key: value for key, value in {**MINIMAL['concept'][0], **(concept or {})}.items() if value is not None}
    entry['binding'] = [
        {
            key: value
            for key, value in {**MINIMAL['concept'][0]['binding'][0], **(binding or {})}.items()
            if value is not None
        }
    ]
    return {'concept': [entry]}


class TomlLoaderTests(unittest.TestCase):
    def test_parses_a_minimal_numeric_concept(self) -> None:
        (concept,) = parse_concepts(MINIMAL)
        self.assertEqual((concept.kind, concept.unit, concept.states), (Kind.MONEY, '', ()))
        self.assertEqual(concept.bindings[0].minimum, 0.0)
        self.assertIsNone(concept.bindings[0].maximum)

    def test_category_codes_are_integer_keyed(self) -> None:
        document = with_changes(
            {'kind': 'category', 'states': [{'key': 'yes', 'label': 'Yes'}]},
            {'codes': {'1': 'yes'}, 'dropped': {'-2': 'Not asked'}, 'min': None},
        )
        binding = parse_concepts(document)[0].bindings[0]
        self.assertEqual((dict(binding.codes), dict(binding.dropped)), ({1: 'yes'}, {-2: 'Not asked'}))

    def test_rejects_malformed_definitions(self) -> None:
        category = {'kind': 'category', 'states': []}
        cases = {
            'unknown keys': with_changes({'colour': 'red'}),
            'is not one of': with_changes({'kind': 'text'}),
            "'title' must not be empty": with_changes({'title': ''}),
            'only category concepts map codes': with_changes(binding={'codes': {'1': 'yes'}}),
            'category concepts have no range': with_changes(category, {'codes': {}}),
            "code 'x' is not an integer": with_changes(category, {'codes': {'x': 'yes'}, 'min': None}),
            'must not be empty': with_changes(binding={'sources': []}),
            "'missing' is required": with_changes(binding={'missing': None}),
            "'-2' must not be empty": with_changes(category, {'codes': {}, 'dropped': {'-2': ''}, 'min': None}),
            "'states' is required": with_changes({'kind': 'category'}, {'codes': {}, 'min': None}),
        }
        for message, document in cases.items():
            with self.subTest(message), self.assertRaisesRegex(ConceptDefinitionError, message):
                parse_concepts(document)


if __name__ == '__main__':
    unittest.main()
