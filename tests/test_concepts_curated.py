"""The curated concepts file validates against the real dictionary, and its codes follow the dictionary's labels.

Which sources, waves and ranges each concept uses is proven against the legacy domain cards by
`tests/test_domain_cards_golden.py`.
"""

import unittest

from explorer.composition import build_concepts, connect
from explorer.modules.concepts import ConceptNotFound, Kind, MissingReason, SurveyModule
from tests.user_concepts import temp_store_path

# Its labels say 'Refused/ Not Available', but refusal is an interview outcome here, not a missing answer.
OUTCOME = 'interview_outcome'
MISSING_WORDS = ('missing', 'refus', "don't know", 'not applicable', 'not asked', 'dead: no data')
# Missing codes a wave's dictionary does not label but its data holds: 15 wave 4 genders are -9, "Don't know" in
# waves 1 to 3.
UNLABELLED_MISSING = {('gender', 4): {-9}}
# The reported concepts read the adult, child and proxy questionnaires as one group, because they ask the same question
# (docs/design/phase7.md §4.2). Enrolment reads all three questionnaires as one group (docs/design/phase6.md §4.3).
SHARED_GROUPS = {'reported_gender': 'reported', 'reported_birth_year': 'reported', 'currently_enrolled': 'enrolment'}


def missing_label(label: str) -> bool:
    """The label wording the legacy domain cards used to recognise missing codes."""
    folded = label.casefold().replace('\N{RIGHT SINGLE QUOTATION MARK}', "'")
    return any(word in folded for word in MISSING_WORDS)


class CuratedConceptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.facade = build_concepts(cls.connection, temp_store_path())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def test_validates_without_errors_against_the_real_dictionary(self) -> None:
        report = self.facade.validate()
        self.assertEqual(report.errors, ())
        self.assertEqual(report.warnings, ())

    def test_each_source_treats_exactly_its_missing_labelled_codes_as_missing(self) -> None:
        concepts = self.facade.list_concepts()
        self.assertEqual(len(concepts), 39)
        for concept in concepts:
            if concept.key == OUTCOME:
                continue
            for binding in concept.bindings:
                for source in binding.sources:
                    self.assertEqual(source.group, SHARED_GROUPS.get(concept.key, source.module))
                    self.assertEqual(dict(source.dropped), {})
                    for wave in binding.waves:
                        with self.subTest(concept=concept.key, wave=wave, column=source.column):
                            variable = self.facade.source_variable(wave, source)
                            assert variable is not None
                            labels = variable.codes
                            missing = {code for code, label in labels.items() if missing_label(label)}
                            missing |= UNLABELLED_MISSING.get((concept.key, wave), set())
                            self.assertEqual(source.missing, missing)
                            if concept.kind is Kind.CATEGORY:
                                usable = {code for code, label in labels.items() if code >= 0 and code not in missing}
                                self.assertEqual(set(source.codes), usable)
                                self.assertEqual((binding.minimum, binding.maximum), (None, None))
                            else:
                                self.assertEqual(dict(source.codes), {})

    def test_interview_outcome_maps_every_labelled_code_and_treats_none_as_missing(self) -> None:
        concept = self.facade.get_concept(OUTCOME)
        for binding in concept.bindings:
            (source,) = binding.sources
            self.assertEqual((source.module, source.column, source.missing), (SurveyModule.LINK, 'ind_outcome', set()))
            for wave in binding.waves:
                with self.subTest(wave=wave):
                    variable = self.facade.source_variable(wave, source)
                    assert variable is not None
                    self.assertEqual(set(source.codes), set(variable.codes))

    def test_seed_concepts_read_the_overview_filter_columns(self) -> None:
        expected = {
            'age': (SurveyModule.INDIVIDUAL_DERIVED, 'best_age_yrs'),
            'gender': (SurveyModule.INDIVIDUAL_DERIVED, 'best_gen'),
            'race': (SurveyModule.INDIVIDUAL_DERIVED, 'best_race'),
            'employment_status': (SurveyModule.INDIVIDUAL_DERIVED, 'empl_stat'),
            OUTCOME: (SurveyModule.LINK, 'ind_outcome'),
            'household_residents': (SurveyModule.HOUSEHOLD_DERIVED, 'hhsizer'),
            'household_income': (SurveyModule.HOUSEHOLD_DERIVED, 'hhincome'),
        }
        for key, column in expected.items():
            with self.subTest(key):
                self.assertEqual(self.facade.bound_waves(key), (1, 2, 3, 4))
                for wave in range(1, 5):
                    self.assertEqual([(s.module, s.column) for s in self.facade.plan(key, wave).sources], [column])
        age = self.facade.plan('age', 3)
        self.assertEqual((age.kind, age.minimum, age.maximum), (Kind.NUMBER, 0, 130))

    def test_marital_status_reads_adult_then_proxy_answers_and_best_marstt_in_wave_4(self) -> None:
        for wave in (1, 2, 3):
            sources = self.facade.plan('marital_status', wave).sources
            self.assertEqual(
                [(s.module, s.column, s.group) for s in sources],
                [
                    (SurveyModule.ADULT, 'a_marstt', 'adult'),
                    (SurveyModule.PROXY, 'p_marstt', 'proxy'),
                ],
            )
        (source,) = self.facade.plan('marital_status', 4).sources
        self.assertEqual(source.column, 'best_marstt')

    def test_bound_waves_and_missing_reasons(self) -> None:
        self.assertEqual(self.facade.bound_waves('net_worth'), (4,))
        self.assertEqual(self.facade.bound_waves('weekly_work_hours'), (1, 2, 3, 4))
        with self.assertRaises(ConceptNotFound):
            self.facade.bound_waves('no_such_concept')
        self.assertEqual(
            self.facade.missing_reasons(),
            {'not_collected', 'no_record', 'missing_code', 'out_of_range', 'unmapped', 'incomplete', 'no_relative'},
        )
        self.assertEqual(self.facade.missing_reasons(), frozenset(MissingReason))


if __name__ == '__main__':
    unittest.main()
