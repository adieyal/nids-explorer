"""The curated concepts file validates against the real dictionary and reproduces today's domain indicators."""

import unittest

from explorer.composition import build_concepts, connect
from explorer.data import Dataset
from explorer.domains import DOMAINS, Indicator, Measure, missing_label, source_variable
from explorer.modules.concepts import Concept, Kind

WAVES = (1, 2, 3, 4)


class CuratedConceptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.facade = build_concepts(cls.connection)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def test_validates_without_errors_against_the_real_dictionary(self) -> None:
        report = self.facade.validate()
        self.assertEqual(report.errors, ())
        self.assertEqual(report.warnings, ())

    def test_reproduces_every_domain_indicator(self) -> None:
        indicators = [indicator for domain in DOMAINS.values() for indicator in domain.indicators]
        concepts = {concept.title: concept for concept in self.facade.list_concepts()}
        self.assertEqual(len(concepts), 16)
        self.assertEqual(sorted(concepts), sorted(indicator.title for indicator in indicators))
        with Dataset() as data:
            for indicator in indicators:
                concept = concepts[indicator.title]
                with self.subTest(indicator.title):
                    self.assertEqual(concept.kind.value, indicator.measure.value)
                    self.assertEqual((concept.unit, concept.note), (indicator.unit, indicator.note))
                    for wave in WAVES:
                        self.assert_wave_matches(data, concept, indicator, wave)

    def assert_wave_matches(self, data: Dataset, concept: Concept, indicator: Indicator, wave: int) -> None:
        present = [
            (source, variable)
            for source in indicator.sources
            if (variable := source_variable(data, wave, source)) is not None
        ]
        bindings = [binding for binding in concept.bindings if wave in binding.waves]
        if not present:
            self.assertEqual(bindings, [], f'wave {wave} should not be collected')
            return
        (binding,) = bindings
        self.assertEqual(
            [(source.module, source.column) for source in binding.sources],
            [(source.module.value, source.column) for source, _ in present],
            f'wave {wave} sources',
        )
        self.assertEqual([source.group for source in binding.sources], [source.module for source in binding.sources])
        for source, (_, variable) in zip(binding.sources, present, strict=True):
            labels = {int(code): label for code, label in variable.codes.items()}
            missing = {code for code, label in labels.items() if missing_label(label)}
            self.assertEqual(source.missing, missing, f'wave {wave} {source.column} missing codes')
            if indicator.measure is Measure.CATEGORY:
                category = {code for code, label in labels.items() if not missing_label(label) and code >= 0}
                self.assertEqual(set(source.codes), category, f'wave {wave} {source.column} category codes')
                self.assertEqual(dict(source.dropped), {})
            else:
                self.assertEqual(dict(source.codes), {})
        if indicator.measure is Measure.CATEGORY:
            self.assertEqual((binding.minimum, binding.maximum), (None, None))
        else:
            self.assertEqual(concept.kind is Kind.CATEGORY, False)
            self.assertEqual((binding.minimum, binding.maximum), (indicator.minimum, indicator.maximum))


if __name__ == '__main__':
    unittest.main()
