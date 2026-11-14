"""Derived concept values in real DuckDB (docs/design/phase5.md §5.5): the SQL equals the language evaluator, and the
seed concepts and the consumers read them. Read-only on the survey file; the user concepts live in a temporary store."""

from __future__ import annotations

from collections import Counter
import math
import unittest

from explorer.composition import (
    build_concepts,
    build_distributions,
    build_domains,
    build_rules,
    build_trajectories,
    connect,
)
from explorer.modules.concepts import Entity, Kind, MissingReason
from explorer.modules.language import Compare, Missing, Number, Reading, ReadingValue, Relation, ViewWave, derive
from explorer.modules.trajectories import Cohort
from tests.user_concepts import temp_store_path

WAVES = (1, 4)
USER_CONCEPTS = {
    'my.income_rounded': 'round(household_income / household_residents, 2)',
    'my.earnings_per_member': 'sum(members, monthly_take_home_pay) / count(members)',
    'my.age_spread': 'max(members, age@view) - min(members, age)',
    'my.mean_age': 'mean(members, age)',
    'my.many_children': 'count(members where age < 15) > 2',
    'my.employed_teen': 'age in 13..19 and employment_status = employed',
    'my.rich_adult': 'household_income > 5000 and age >= 18',
    'my.marriage': 'marital_status@first = never_married and marital_status@last = married',
    'my.partnered': (
        'recode marital_status:\n  partnered = {married, living_with_partner}\n'
        '  alone = {never_married, widowed, divorced_separated}'
    ),
    'my.age_band': 'bins age:\n  child "Under 15" = ..<15\n  older "65 and over" = 65..',
    'my.per_head_a_year': 'income_per_capita * 12',
    'my.impossible': 'age / (age - age)',
}
ROUNDED = 0.0100001  # DuckDB's round can differ by the last digit where the evaluator rounds a decimal tie up
SEEDS = ('income_per_capita', 'dependency_ratio')


class Derived(unittest.TestCase):
    """The survey, a temporary user store holding `USER_CONCEPTS`, and the evaluator as the reference."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.survey = connect()
        cls.addClassCleanup(cls.survey.close)
        cls.store_path = temp_store_path()
        cls.concepts = build_concepts(cls.survey, cls.store_path)
        for key, text in USER_CONCEPTS.items():
            cls.concepts.create_concept(key, key, text, None, '')
        cls.links: dict[int, dict[int, tuple[int | None, bool]]] = {}
        for wave in range(1, 5):
            rows = cls.survey.execute(
                'SELECT pid, hhid, coalesce(is_resident, FALSE) FROM person_wave WHERE wave = ?', [wave]
            ).fetchall()
            cls.links[wave] = {int(pid): (int(hhid) if hhid is not None else None, bool(r)) for pid, hhid, r in rows}
        cls.columns: dict[tuple[str, int], dict[int, ReadingValue] | None] = {}

    def column(self, concept: str, wave: int) -> dict[int, ReadingValue] | None:
        """The concept's values keyed by person or household, as the evaluator reads them; None if not collected."""
        key = (concept, wave)
        if key not in self.columns:
            if not self.concepts.plan(concept, wave).collected:
                self.columns[key] = None
            else:
                categorical = self.concepts.get_concept(concept).kind is Kind.CATEGORY
                self.columns[key] = {
                    row.id: (
                        Missing(row.missing_reason.value)
                        if row.missing_reason is not None
                        else (row.state if categorical else row.value)
                    )
                    for row in self.concepts.values(concept, wave)
                    if categorical or row.missing_reason is not None or row.value is not None
                }
        return self.columns[key]

    def expected(self, key: str, wave: int) -> dict[int, ReadingValue]:
        """The evaluator's value of the derived concept for every person or household of the wave."""
        plan = self.concepts.plan(key, wave)
        derivation = plan.derivation
        assert derivation is not None
        inputs = derivation.inputs
        people = self.links[wave]
        members: dict[int, list[int]] = {}
        for pid, (hhid, resident) in people.items():
            if hhid is not None and resident:
                members.setdefault(hhid, []).append(pid)

        def read(concept: str, at: int, ident: int) -> ReadingValue:
            column = self.column(concept, at)
            if column is None:
                return Missing(MissingReason.NOT_COLLECTED.value)
            return column.get(ident, Missing(MissingReason.NO_RECORD.value))

        results: dict[int, ReadingValue] = {}
        if plan.entity is Entity.PERSON:
            for pid in people:
                values: dict[tuple[str, int], ReadingValue] = {}
                for (concept, at), item in inputs.items():
                    if item.entity is Entity.PERSON:
                        values[(concept, at)] = read(concept, at, pid)
                    else:
                        hhid = self.links[at].get(pid, (None, False))[0]
                        values[(concept, at)] = (
                            Missing(MissingReason.NO_RECORD.value) if hhid is None else read(concept, at, hhid)
                        )
                results[pid] = derive(derivation.definition, wave, values)
        else:
            household_inputs = {key: item for key, item in inputs.items() if item.entity is Entity.HOUSEHOLD}
            person_inputs = {key: item for key, item in inputs.items() if item.entity is Entity.PERSON}
            for hhid in {hhid for hhid, _ in people.values() if hhid is not None}:
                values = {(concept, at): read(concept, at, hhid) for concept, at in household_inputs}
                found = [
                    {(concept, at): read(concept, at, pid) for concept, at in person_inputs}
                    for pid in members.get(hhid, [])
                ]
                results[hhid] = derive(derivation.definition, wave, values, found)
        return results

    def assert_matches_evaluator(self, key: str, wave: int, tolerance: float = 1e-9) -> None:
        got = {row.id: row for row in self.concepts.values(key, wave)}
        want = self.expected(key, wave)
        self.assertEqual(set(got), set(want), f'{key} wave {wave}: ids')
        differ = []
        for ident, expectation in want.items():
            row = got[ident]
            if isinstance(expectation, Missing):
                same = (
                    row.missing_reason is not None
                    and row.missing_reason.value == expectation.reason
                    and row.value is None
                    and row.state is None
                )
            elif isinstance(expectation, str):
                same = row.missing_reason is None and row.state == expectation and row.value is None
            else:
                same = (
                    row.missing_reason is None
                    and row.value is not None
                    and math.isclose(row.value, expectation, rel_tol=tolerance, abs_tol=tolerance)
                )
            if not same or row.source is not None:
                differ.append((ident, expectation, row))
        self.assertEqual(differ[:3], [], f'{key} wave {wave}: {len(differ)} of {len(want)} differ')


class DerivedValueTests(Derived):
    def test_the_seed_concepts_have_values_that_equal_the_evaluator(self) -> None:
        for key in SEEDS:
            for wave in WAVES:
                with self.subTest(key=key, wave=wave):
                    self.assertGreater(len(self.concepts.values(key, wave)), 7000)
                    self.assert_matches_evaluator(key, wave)

    def test_income_per_capita_is_income_over_residents(self) -> None:
        income, residents = self.column('household_income', 1), self.column('household_residents', 1)
        assert income is not None and residents is not None
        rows = {row.id: row for row in self.concepts.values('income_per_capita', 1)}
        self.assertEqual(len(rows), 7296)
        household = next(
            hhid
            for hhid, value in income.items()
            if isinstance(value, float) and isinstance(residents.get(hhid), float) and residents[hhid] > 2
        )
        self.assertAlmostEqual(rows[household].value or math.nan, income[household] / residents[household])  # type: ignore[operator]
        self.assertIsNone(rows[household].source)

    def test_the_dependency_ratio_reports_zero_working_age_and_unknown_ages_as_missing(self) -> None:
        for wave, households in ((1, 7296), (4, 11895)):
            with self.subTest(wave=wave):
                rows = self.concepts.values('dependency_ratio', wave)
                reasons = {row.missing_reason for row in rows}
                self.assertEqual(len(rows), households)
                self.assertLessEqual({None, MissingReason.OUT_OF_RANGE, MissingReason.INCOMPLETE}, reasons)
                self.assertTrue(all(row.state is None and row.source is None for row in rows))

    def test_formulas_aggregates_flags_recodes_and_bins_equal_the_evaluator(self) -> None:
        for key in USER_CONCEPTS:
            for wave in WAVES:
                with self.subTest(key=key, wave=wave):
                    self.assert_matches_evaluator(key, wave, ROUNDED if key == 'my.income_rounded' else 1e-9)

    def test_a_person_flag_with_a_quantifier_equals_the_evaluator(self) -> None:
        self.concepts.create_concept(
            'my.back_to_work',
            'back',
            'employment_status = unemployed_strict and (exists wave a < view: employment_status@a = employed)',
            None,
            '',
        )
        self.assert_matches_evaluator('my.back_to_work', 4)

    def test_values_for_persons_are_those_of_the_full_relation_restricted(self) -> None:
        people = sorted(self.links[1])[1000:1400]
        households = {self.links[1][pid][0] for pid in people}
        for key, scope in (
            ('my.employed_teen', set(people)),
            ('income_per_capita', households),
            ('my.partnered', set(people)),
        ):
            with self.subTest(key=key):
                everyone = {row.id: row for row in self.concepts.values(key, 1)}
                found = {row.id: row for row in self.concepts.values(key, 1, frozenset(people))}
                self.assertEqual(found, {ident: row for ident, row in everyone.items() if ident in scope})

    def test_a_missing_member_age_makes_the_count_incomplete(self) -> None:
        ages = self.column('age', 1)
        assert ages is not None
        households = {
            self.links[1][pid][0]
            for pid, (_, resident) in self.links[1].items()
            if resident and isinstance(ages.get(pid), Missing)
        }
        rows = {row.id: row for row in self.concepts.values('my.many_children', 1)}
        self.assertTrue(households)
        self.assertTrue(
            all(
                rows[hhid].missing_reason is MissingReason.INCOMPLETE
                for hhid in households
                if hhid is not None and hhid in rows
            )
        )


class DerivedConsumerTests(Derived):
    """A derived concept read by each module that reads concept values."""

    def test_a_distribution_counts_the_usable_values(self) -> None:
        distributions = build_distributions(self.survey, self.concepts)
        usable = [row for row in self.concepts.values('income_per_capita', 1) if row.missing_reason is None]
        shown = distributions.distribution('income_per_capita', 1, None, None)
        self.assertEqual((shown.total, sum(bar.count for bar in shown.bars)), (len(usable), len(usable)))

    def test_a_domain_card_names_no_source(self) -> None:
        domains = build_domains(self.concepts, build_distributions(self.survey, self.concepts), self.store_path)
        rows = {row.id: row for row in self.concepts.values('income_per_capita', 1)}
        pid, hhid = next((pid, hhid) for pid, (hhid, _) in sorted(self.links[1].items()) if hhid in rows)
        card = domains.card('income_per_capita', 1, pid=pid, hhid=hhid, persons=None, cohort_name=None)
        self.assertIsNone(card.source)
        self.assertEqual((card.available, card.value), (True, rows[hhid].value))
        self.assertEqual(card.population, 'Wave 1 · people with usable values')
        self.assertIsNotNone(card.numeric)

    def test_a_card_for_an_unselected_household_names_no_source_either(self) -> None:
        domains = build_domains(self.concepts, build_distributions(self.survey, self.concepts), self.store_path)
        card = domains.card('income_per_capita', 1, pid=min(self.links[1]), hhid=None, persons=None, cohort_name=None)
        self.assertEqual((card.source, card.available, card.value), (None, False, 'No household selected'))
        self.assertEqual(card.population, 'Wave 1 · people with usable values')

    def test_a_card_counts_a_derived_category_by_state(self) -> None:
        """A user flag and a user recode: the card's bars, shares and shown value are states, not source codes."""
        domains = build_domains(self.concepts, build_distributions(self.survey, self.concepts), self.store_path)
        for key in ('my.employed_teen', 'my.partnered'):
            with self.subTest(key=key):
                rows = {row.id: row for row in self.concepts.values(key, 1)}
                labels = {state.key: state.label for state in self.concepts.get_concept(key).states}
                usable = Counter(row.state for row in rows.values() if row.missing_reason is None)
                pid = next(pid for pid in sorted(rows) if rows[pid].missing_reason is None)
                state = rows[pid].state
                self.assertIsNotNone(state)
                card = domains.card(key, 1, pid=pid, hhid=None, persons=None, cohort_name=None)
                self.assertEqual(
                    (card.available, card.source, card.value, card.raw), (True, None, labels[str(state)], state)
                )
                self.assertEqual((card.total, card.excluded), (len(rows), len(rows) - sum(usable.values())))
                self.assertAlmostEqual(card.same_percent or 0, 100 * usable[state] / sum(usable.values()))
                self.assertEqual(
                    {bar.label: bar.count for bar in card.categories},
                    {labels[str(each)]: count for each, count in usable.items()},
                )
                self.assertEqual([bar.label for bar in card.categories if bar.current], [labels[str(state)]])

    def test_a_rule_selects_by_a_derived_reading(self) -> None:
        rules = build_rules(self.survey, self.concepts)
        rule = Compare(Reading('income_per_capita', ViewWave()), Relation.GREATER, Number(2000))
        incomes = {row.id: row.value for row in self.concepts.values('income_per_capita', 1)}
        want = sorted(
            pid
            for pid, (hhid, _) in self.links[1].items()
            if (incomes.get(hhid) or 0) > 2000  # type: ignore[arg-type]
        )
        self.assertEqual(list(rules.matching_people(rule, 1)), want)

    def test_a_trajectory_follows_a_derived_category(self) -> None:
        distributions = build_distributions(self.survey, self.concepts)
        trajectories = build_trajectories(self.survey, self.concepts, distributions)
        followed = trajectories.trajectory('my.partnered', Cohort(1, None), None)
        self.assertEqual((followed.concept, followed.size), ('my.partnered', len(self.links[1])))
        self.assertEqual(sum(followed.paths.values()), followed.size)

    def test_a_person_timeline_has_a_derived_row(self) -> None:
        distributions = build_distributions(self.survey, self.concepts)
        trajectories = build_trajectories(self.survey, self.concepts, distributions)
        timeline = trajectories.timeline(next(iter(sorted(self.links[1]))), ['my.partnered', 'income_per_capita'])
        rows = {row.concept: row for row in timeline.rows}
        self.assertIsNotNone(rows['my.partnered'].cells)
        self.assertIsNotNone(rows['income_per_capita'].cells)


if __name__ == '__main__':
    unittest.main()
