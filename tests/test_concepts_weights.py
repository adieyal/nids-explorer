"""The survey weights as concepts: which column each kind reads in each wave (docs/design/phase7.md §2.3, ADR 0020)."""

import unittest

from explorer.composition import build_concepts, connect
from explorer.modules.concepts import Entity, Kind, WeightKind, WeightUnavailable
from tests.user_concepts import temp_store_path


class WeightConceptTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.facade = build_concepts(cls.connection, temp_store_path())

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def test_both_weights_are_curated_concepts_that_validate(self) -> None:
        report = self.facade.validate()
        self.assertEqual((report.errors, report.warnings), ((), ()))
        keys = {concept.key: concept for concept in self.facade.list_concepts()}
        household, panel = keys['household_weight'], keys['panel_weight']
        self.assertEqual((household.entity, household.kind), (Entity.HOUSEHOLD, Kind.NUMBER))
        self.assertEqual((panel.entity, panel.kind), (Entity.PERSON, Kind.NUMBER))
        self.assertEqual(self.facade.bound_waves('household_weight'), (1, 2, 3, 4))
        self.assertEqual(self.facade.bound_waves('panel_weight'), (2, 3, 4))

    def test_the_cross_sectional_plan_reads_the_household_weight_of_each_wave_for_residents(self) -> None:
        for wave in (1, 2, 3, 4):
            with self.subTest(wave=wave):
                weight = self.facade.weight_plan(WeightKind.CROSS_SECTIONAL, wave)
                self.assertEqual(
                    (weight.kind, weight.wave, weight.resident_only), (WeightKind.CROSS_SECTIONAL, wave, True)
                )
                self.assertEqual(weight.value, self.facade.plan('household_weight', wave))
                (source,) = weight.value.sources
                self.assertEqual((source.module.value, source.column), ('household_derived', 'wgt'))

    def test_the_panel_plan_reads_the_person_weight_of_waves_2_to_4(self) -> None:
        for wave in (2, 3, 4):
            with self.subTest(wave=wave):
                weight = self.facade.weight_plan(WeightKind.PANEL, wave)
                self.assertEqual((weight.kind, weight.wave, weight.resident_only), (WeightKind.PANEL, wave, False))
                self.assertEqual(weight.value, self.facade.plan('panel_weight', wave))
                (source,) = weight.value.sources
                self.assertEqual((source.module.value, source.column), ('individual_derived', 'pweight'))

    def test_the_panel_weight_is_not_collected_in_wave_1(self) -> None:
        with self.assertRaises(WeightUnavailable) as raised:
            self.facade.weight_plan(WeightKind.PANEL, 1)
        self.assertEqual((raised.exception.kind, raised.exception.wave), (WeightKind.PANEL, 1))

    def test_a_wave_outside_the_survey_has_no_weight(self) -> None:
        with self.assertRaises(WeightUnavailable):
            self.facade.weight_plan(WeightKind.CROSS_SECTIONAL, 5)
