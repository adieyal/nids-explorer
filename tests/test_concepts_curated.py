"""The curated concepts file validates against the real dictionary, and its codes follow the dictionary's labels.

Which sources, waves and ranges each concept uses is proven against the legacy domain cards by
`tests/test_domain_cards_golden.py`.
"""

import unittest

from explorer.composition import build_concepts, connect
from explorer.modules.concepts import Kind

MISSING_WORDS = ('missing', 'refus', "don't know", 'not applicable', 'not asked', 'dead: no data')


def missing_label(label: str) -> bool:
    """The label wording the legacy domain cards used to recognise missing codes."""
    folded = label.casefold().replace('\N{RIGHT SINGLE QUOTATION MARK}', "'")
    return any(word in folded for word in MISSING_WORDS)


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

    def test_each_source_treats_exactly_its_missing_labelled_codes_as_missing(self) -> None:
        concepts = self.facade.list_concepts()
        self.assertEqual(len(concepts), 16)
        for concept in concepts:
            for binding in concept.bindings:
                for source in binding.sources:
                    self.assertEqual(source.group, source.module)
                    self.assertEqual(dict(source.dropped), {})
                    for wave in binding.waves:
                        with self.subTest(concept=concept.key, wave=wave, column=source.column):
                            variable = self.facade.source_variable(wave, source)
                            assert variable is not None
                            labels = variable.codes
                            missing = {code for code, label in labels.items() if missing_label(label)}
                            self.assertEqual(source.missing, missing)
                            if concept.kind is Kind.CATEGORY:
                                usable = {code for code, label in labels.items() if code >= 0 and code not in missing}
                                self.assertEqual(set(source.codes), usable)
                                self.assertEqual((binding.minimum, binding.maximum), (None, None))
                            else:
                                self.assertEqual(dict(source.codes), {})


if __name__ == '__main__':
    unittest.main()
