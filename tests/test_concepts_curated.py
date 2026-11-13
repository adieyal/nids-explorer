"""The curated concepts file validates against the real dictionary and reproduces today's domain indicators."""

import unittest

from explorer.composition import build_concepts
from explorer.data import Dataset
from explorer.domains import DOMAINS, Indicator, Measure, missing_label, source_variable
from explorer.modules.concepts import Concept, Kind

WAVES = (1, 2, 3, 4)


class CuratedConceptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.facade = build_concepts()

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
        labels = [{int(code): label for code, label in variable.codes.items()} for _, variable in present]
        missing = {code for codes in labels for code, label in codes.items() if missing_label(label)}
        self.assertEqual(binding.missing, missing, f'wave {wave} missing codes')
        if indicator.measure is Measure.CATEGORY:
            category = {
                code for codes in labels for code, label in codes.items() if not missing_label(label) and code >= 0
            }
            self.assertEqual(set(binding.codes), category, f'wave {wave} category codes')
            self.assertEqual(binding.dropped, {})
            self.assertEqual((binding.minimum, binding.maximum), (None, None))
        else:
            self.assertEqual(concept.kind is Kind.CATEGORY, False)
            self.assertEqual((binding.minimum, binding.maximum), (indicator.minimum, indicator.maximum))


if __name__ == '__main__':
    unittest.main()
