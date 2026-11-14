"""Relational SQL in real DuckDB (docs/design/phase6.md §2.3, §3, §4.1, §4.3, §9.1): the household graph fragments,
relative readings, `moved` and `resident_overlap` in rules and derived concepts, relation concepts and `skip_null`.

Every expectation is a figure the design measured or an independent query over the roster; none is derived from the
SQL under test. Trees are built by hand, so these tests need no parser. Read-only on the survey file."""

from __future__ import annotations

import unittest

from explorer.composition import build_concepts, connect
from explorer.modules.concepts import (
    DerivedPlan,
    Entity,
    FrozenMap,
    Kind,
    MissingReason,
    Source,
    SurveyModule,
    ValuePlan,
)
from explorer.modules.kinship import Coresidence, coresidence
from explorer.modules.language import (
    And,
    Compare,
    FixedWave,
    Flag,
    Formula,
    HouseholdAt,
    InRange,
    InStates,
    IsMissing,
    Moved,
    Not,
    Number,
    Observed,
    ObservedWave,
    Or,
    Overlap,
    Predicate,
    PreviousWave,
    Reading,
    Relation,
    Relative,
    ViewWave,
    WaveVar,
)
from explorer.persistence.duckdb.concepts.values import DuckDbConceptValues, relation
from explorer.persistence.duckdb.expressions import household_wave
from explorer.persistence.duckdb.households.graph import KIN_SQL, LINKS_SQL
from explorer.persistence.duckdb.kinship.relatives import DuckDbRelatives
from explorer.persistence.duckdb.rules.matching import DuckDbPeopleMatcher, explained, selection
from tests.user_concepts import temp_store_path

MOTHER, FATHER, PARTNER = Relative.MOTHER, Relative.FATHER, Relative.PARTNER
FIRST = FixedWave(1)

# §4.1's measured counts per wave (waves 1 / 2 / 3 / 4); partner counts follow §2.3's rule.
MOTHER_COUNTS = {
    'co_resident': (12_261, 15_052, 16_109, 17_537),
    'in_other_household': (9, 1_116, 2_044, 3_271),
    'absent': (7_904, 8_686, 7_852, 8_008),
    'deceased': (7_898, 6_268, 8_739, 10_799),
    'missing(missing_code)': (154, 2_963, 2_653, 2_722),
    'missing(no_record)': (2_915, 1_131, 5_339, 10_427),
}
PARTNER_COUNTS = {
    'co_resident': (6_010, 5_443, 5_732, 6_407),
    'in_other_household': (3, 197, 188, 207),
    'absent': (2_823, 1_449, 2_517, 3_471),
    'deceased': (1_512, 1_026, 1_369, 2_068),
    'no_partner': (17_819, 358, 0, 12_524),
    'missing(missing_code)': (59, 25_612, 27_591, 17_660),
    'missing(no_record)': (2_915, 1_131, 5_339, 10_427),
}
MOVED_ADJACENT = {(1, 2): 2_199, (2, 3): 2_823, (3, 4): 3_583}  # §3.2, total 8,605
MOVED_APART = {(1, 3): 3_715, (1, 4): 5_406, (2, 4): 4_737}  # §3.4
RESIDENT_IN_BOTH = {(1, 2): 27_350, (2, 3): 31_108, (3, 4): 32_892}  # §3.2
OVERLAP_BELOW_HALF = {(1, 2): 2_215, (2, 3): 2_743, (3, 4): 3_743}  # §3.2's M1, 8,701 in all


class Relational(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.survey = connect()
        cls.addClassCleanup(cls.survey.close)
        cls.concepts = build_concepts(cls.survey, temp_store_path())
        cls.matcher = DuckDbPeopleMatcher(cls.survey)

    def select(self, predicate: Predicate, view_wave: int, *reads: tuple[str, int]) -> set[int]:
        plans = {read: self.concepts.plan(*read) for read in reads}
        return set(self.matcher.matching_people(predicate, view_wave, plans, 60.0))

    def pids(self, sql: str, *parameters: object) -> set[int]:
        return {int(row[0]) for row in self.survey.execute(sql, list(parameters)).fetchall()}

    def derived(
        self, definition: Flag | Formula, wave: int, *reads: tuple[str, int], kind: Kind = Kind.CATEGORY
    ) -> ValuePlan:
        inputs = FrozenMap({read: self.concepts.plan(*read) for read in reads})
        return ValuePlan('x', wave, Entity.PERSON, kind, (), None, None, derivation=DerivedPlan(definition, inputs))

    def rows(self, plan: ValuePlan, columns: str = 'state, missing_reason') -> dict[tuple[object, ...], int]:
        compiled = relation(plan, None)
        found = self.survey.execute(
            f'SELECT {columns}, count(*) FROM ({compiled.sql}) GROUP BY ALL', dict(compiled.parameters)
        ).fetchall()
        return {tuple(row[:-1]): int(row[-1]) for row in found}


class HouseholdGraphTests(Relational):
    def test_links_carry_each_households_resident_count(self) -> None:
        wrong = self.survey.execute(
            f"""SELECT count(*) FROM ({LINKS_SQL}) l WHERE
            first_residents <> (SELECT count(DISTINCT pid) FROM household_membership
                WHERE r_pres = 1 AND pid > 0 AND wave = l.first_wave AND hhid = l.first_hhid)
            OR second_residents <> (SELECT count(DISTINCT pid) FROM household_membership
                WHERE r_pres = 1 AND pid > 0 AND wave = l.second_wave AND hhid = l.second_hhid)
            OR shared > least(first_residents, second_residents)"""
        ).fetchone()
        self.assertEqual((0,), wrong)

    def test_kin_has_one_row_per_person_wave_and_relative(self) -> None:
        total, distinct = self.survey.execute(
            f"""SELECT count(*), count(DISTINCT (wave, pid, relative)) FROM ({KIN_SQL})"""
        ).fetchone()  # type: ignore[misc]
        people = self.survey.execute('SELECT count(*) FROM person_wave').fetchone()
        assert people is not None
        self.assertEqual(total, distinct)
        self.assertEqual(3 * people[0], total)

    def test_kin_partners_are_the_recorded_ones(self) -> None:
        found = self.survey.execute(
            f"SELECT wave, count(kin_pid) FROM ({KIN_SQL}) WHERE relative = 'partner' GROUP BY wave ORDER BY wave"
        ).fetchall()
        self.assertEqual([(1, 7_059), (2, 5_727), (3, 6_453), (4, 7_552)], found)  # §1.3


class MovedTests(Relational):
    def moved(self, first: int, second: int, view: int | None = None) -> set[int]:
        return self.select(Moved(FixedWave(first), FixedWave(second)), view or first)

    def test_moved_totals_are_the_designs(self) -> None:
        found = {pair: len(self.moved(*pair)) for pair in MOVED_ADJACENT}
        self.assertEqual(MOVED_ADJACENT, found)
        self.assertEqual(8_605, sum(found.values()))
        self.assertEqual(MOVED_APART, {pair: len(self.moved(*pair)) for pair in MOVED_APART})

    def test_moved_is_symmetric_and_unknown_without_two_households(self) -> None:
        for first, second in ((1, 2), (2, 4)):
            with self.subTest(first=first, second=second):
                moved = self.moved(first, second)
                self.assertEqual(moved, self.moved(second, first, view=first))
                stayed = self.select(Not(Moved(FixedWave(first), FixedWave(second))), first)
                both = self.pids(
                    """SELECT a.pid FROM person_wave a JOIN person_wave b ON b.pid = a.pid AND b.wave = ?
                    WHERE a.wave = ? AND a.is_resident AND b.is_resident""",
                    second,
                    first,
                )
                self.assertEqual(both, moved | stayed)
                self.assertFalse(moved & stayed)

    def test_the_resident_in_both_counts_are_the_designs(self) -> None:
        for (first, second), want in RESIDENT_IN_BOTH.items():
            moved = Moved(FixedWave(first), FixedWave(second))
            found = self.select(Or((moved, Not(moved))), first)
            self.assertEqual(want, len(found))

    def test_a_household_with_itself_is_not_moved_whoever_is_missing(self) -> None:
        everyone = self.pids('SELECT pid FROM person_wave WHERE wave = 2')
        self.assertEqual(set(), self.moved(2, 2))
        self.assertEqual(everyone, self.select(Not(Moved(FixedWave(2), FixedWave(2))), 2))

    def test_the_previous_and_view_waves_resolve_against_the_view(self) -> None:
        self.assertEqual(self.moved(2, 3, view=3), self.select(Moved(PreviousWave(), ViewWave()), 3))
        self.assertEqual(3, household_wave(PreviousWave(), 4))

    def test_a_wave_before_the_first_has_no_household(self) -> None:
        predicate = Moved(PreviousWave(), ViewWave())
        self.assertEqual(set(), self.select(predicate, 1))
        self.assertEqual(set(), self.select(Not(predicate), 1))

    def test_moved_combines_with_readings(self) -> None:
        predicate = And((Moved(FixedWave(1), FixedWave(2)), InStates('gender', ('female',), ViewWave())))
        female = self.select(InStates('gender', ('female',), ViewWave()), 1, ('gender', 1))
        self.assertEqual(self.moved(1, 2) & female, self.select(predicate, 1, ('gender', 1)))

    def test_a_non_ground_wave_is_refused(self) -> None:
        with self.assertRaisesRegex(ValueError, 'not ground'):
            selection(Moved(FixedWave(1), WaveVar('a')), 1, {})


class OverlapTests(Relational):
    def below_half(self, first: int, second: int, view: int | None = None) -> set[int]:
        predicate = Compare(
            Overlap(HouseholdAt(FixedWave(first)), HouseholdAt(FixedWave(second))), Relation.LESS, Number(0.5)
        )
        return self.select(predicate, view or first)

    def test_the_share_of_the_first_household_below_half_is_the_designs(self) -> None:
        found = {pair: len(self.below_half(*pair)) for pair in OVERLAP_BELOW_HALF}
        self.assertEqual(OVERLAP_BELOW_HALF, found)
        self.assertEqual(8_701, sum(found.values()))

    def test_the_orientation_is_the_first_argument(self) -> None:
        forward = self.below_half(1, 2)
        backward = self.below_half(2, 1, view=1)
        self.assertNotEqual(forward, backward)
        in_one = self.select(
            Compare(Overlap(HouseholdAt(FixedWave(2)), HouseholdAt(FixedWave(1))), Relation.LESS, Number(0.5)), 1
        )
        self.assertEqual(backward, in_one)

    def test_a_household_found_in_itself_overlaps_fully_and_a_missing_one_is_unknown(self) -> None:
        same = Compare(Overlap(HouseholdAt(ViewWave()), HouseholdAt(FixedWave(2))), Relation.EQUAL, Number(1))
        residents = self.pids('SELECT pid FROM person_wave WHERE wave = 2 AND is_resident')
        self.assertEqual(residents, self.select(same, 2))
        not_one = Compare(Overlap(HouseholdAt(ViewWave()), HouseholdAt(FixedWave(2))), Relation.NOT_EQUAL, Number(1))
        self.assertEqual(set(), self.select(not_one, 2))

    def test_overlap_is_a_share_between_zero_and_one_and_never_zero_for_a_person_in_both(self) -> None:
        pair = (HouseholdAt(FixedWave(1)), HouseholdAt(FixedWave(2)))
        self.assertEqual(set(), self.select(Compare(Overlap(*pair), Relation.AT_MOST, Number(0)), 1))
        self.assertEqual(set(), self.select(Compare(Overlap(*pair), Relation.GREATER, Number(1)), 1))
        in_both = self.pids(
            """SELECT a.pid FROM person_wave a JOIN person_wave b ON b.pid = a.pid AND b.wave = 2
            WHERE a.wave = 1 AND a.is_resident AND b.is_resident"""
        )
        self.assertEqual(in_both, self.select(Compare(Overlap(*pair), Relation.AT_LEAST, Number(0)), 1))

    def test_overlap_arithmetic_and_the_explained_sql_are_runnable(self) -> None:
        predicate = And(
            (
                Compare(Overlap(HouseholdAt(FIRST), HouseholdAt(FixedWave(2))), Relation.LESS, Number(0.5)),
                IsMissing('age', ('no_relative',), ViewWave(), of=MOTHER),
            )
        )
        plans = {('age', 1): self.concepts.plan('age', 1)}
        text = explained(selection(predicate, 1, plans))
        self.assertNotIn('$', text)
        self.assertEqual(
            set(self.matcher.matching_people(predicate, 1, plans, 60.0)),
            {int(row[0]) for row in self.survey.execute(text).fetchall()},
        )


class RelativeReadingTests(Relational):
    def test_a_mothers_employment_at_wave_four(self) -> None:
        employed = InStates('employment_status', ('employed',), ViewWave(), of=MOTHER)
        self.assertEqual(7_503, len(self.select(employed, 4, ('employment_status', 4))))  # §9.2

    def test_a_relatives_number_is_read_where_the_relative_is(self) -> None:
        older = InRange('age', 41, None, True, FixedWave(4), of=MOTHER)
        want = self.pids(
            """SELECT p.pid FROM person_wave p JOIN person_wave m ON m.pid = p.best_mthpid AND m.wave = 4
            WHERE p.wave = 4 AND m.best_age_yrs >= 41"""
        )
        found = self.select(older, 4, ('age', 4))
        self.assertTrue(want)
        self.assertEqual(want, found)

    def test_a_relative_at_another_wave_and_the_persons_own_reading_are_independent(self) -> None:
        mixed = And(
            (
                InRange('age', 41, None, True, FixedWave(1), of=MOTHER),
                InRange('age', None, 20, True, ViewWave()),
            )
        )
        want = self.pids(
            """SELECT p.pid FROM person_wave p JOIN person_wave m ON m.pid = p.best_mthpid AND m.wave = 1
            WHERE p.wave = 1 AND m.best_age_yrs >= 41 AND p.best_age_yrs BETWEEN 0 AND 20"""
        )
        self.assertEqual(want, self.select(mixed, 1, ('age', 1)))

    def test_a_household_concept_is_the_relatives_household(self) -> None:
        lives_alone = InRange('household_residents', 1, 1, True, FixedWave(4), of=MOTHER)
        want = self.pids(
            """SELECT p.pid FROM person_wave p JOIN person_wave m ON m.pid = p.best_mthpid AND m.wave = 4
            JOIN household_derived h ON h.wave = 4 AND h.hhid = m.hhid
            WHERE p.wave = 4 AND h.hhsizer = 1"""
        )
        self.assertTrue(want)
        self.assertEqual(want, self.select(lives_alone, 4, ('household_residents', 4)))

    def test_no_relative_is_a_person_without_a_linked_one(self) -> None:
        missing = IsMissing('age', ('no_relative',), ViewWave(), of=MOTHER)
        want = self.pids('SELECT pid FROM person_wave WHERE wave = 4 AND best_mthpid IS NULL')
        self.assertEqual(want, self.select(missing, 4, ('age', 4)))
        self.assertEqual(
            self.pids('SELECT pid FROM person_wave WHERE wave = 4 AND best_fthpid IS NULL'),
            self.select(IsMissing('age', ('no_relative',), ViewWave(), of=FATHER), 4, ('age', 4)),
        )

    def test_no_record_is_a_person_with_no_record_or_a_relative_with_no_value(self) -> None:
        elsewhere = IsMissing('age', ('no_record',), FixedWave(4), of=MOTHER)
        absent_person = self.pids(
            """SELECT pid FROM person_wave p WHERE wave = 1
            AND NOT EXISTS (SELECT 1 FROM person_wave WHERE pid = p.pid AND wave = 4)"""
        )
        absent_mother = self.pids(
            """SELECT p.pid FROM person_wave p JOIN person_wave q ON q.pid = p.pid AND q.wave = 4
            WHERE p.wave = 1 AND q.best_mthpid IS NOT NULL
            AND NOT EXISTS (SELECT 1 FROM individual_derived m WHERE m.pid = q.best_mthpid AND m.wave = 4)"""
        )
        found = self.select(elsewhere, 1, ('age', 4))
        self.assertEqual(absent_person | absent_mother, found)
        self.assertTrue(absent_person and absent_mother)
        # a person with no record in the wave is `no_record` even where a mother is recorded in wave 1
        self.assertFalse(
            found & self.select(IsMissing('age', ('no_relative',), FixedWave(4), of=MOTHER), 1, ('age', 4))
        )

    def test_a_partner_is_taken_from_the_other_roster_rows_when_the_resident_row_has_none(self) -> None:
        fallback = self.pids(
            """SELECT pid FROM person_wave p WHERE wave = 2 AND NOT EXISTS (
                SELECT 1 FROM household_membership WHERE wave = 2 AND pid = p.pid AND r_pres = 1 AND r_parhpid > 100)
            AND EXISTS (SELECT 1 FROM household_membership WHERE wave = 2 AND pid = p.pid AND r_pres <> 1
                AND r_parhpid > 100)"""
        )
        self.assertTrue(fallback)
        none = IsMissing('age', ('no_relative',), ViewWave(), of=PARTNER)
        self.assertFalse(fallback & self.select(none, 2, ('age', 2)))

    def test_relative_readings_compose_with_the_kleene_connectives(self) -> None:
        employed = InStates('employment_status', ('employed',), ViewWave(), of=MOTHER)
        found = self.select(employed, 4, ('employment_status', 4))
        rest = self.select(Not(employed), 4, ('employment_status', 4))
        unknown = self.pids('SELECT pid FROM person_wave WHERE wave = 4') - found - rest
        self.assertFalse(found & rest)
        self.assertTrue(unknown)
        self.assertLess(
            len(
                self.select(Compare(Reading('age', ViewWave(), of=MOTHER), Relation.GREATER, Number(80)), 4, ('age', 4))
            ),
            len(found),
        )

    def test_a_relative_has_no_first_or_last_observed_wave(self) -> None:
        with self.assertRaisesRegex(ValueError, 'one wave'):
            self.select(InRange('age', 1, None, True, ObservedWave(Observed.FIRST), of=MOTHER), 1, ('age', 1))

    def test_the_explained_sql_is_runnable_and_names_no_parameter(self) -> None:
        predicate = Or(
            (
                InStates('employment_status', ('employed',), FixedWave(4), of=MOTHER),
                Moved(FixedWave(3), FixedWave(4)),
            )
        )
        plans = {('employment_status', 4): self.concepts.plan('employment_status', 4)}
        text = explained(selection(predicate, 4, plans))
        self.assertNotIn('$', text)
        self.assertEqual(
            set(self.matcher.matching_people(predicate, 4, plans, 60.0)),
            {int(row[0]) for row in self.survey.execute(text).fetchall()},
        )


class DerivedRelationalTests(Relational):
    def test_moved_since_the_previous_wave_counts_the_designs_events(self) -> None:
        for wave, want in ((2, 2_199), (3, 2_823), (4, 3_583)):
            with self.subTest(wave=wave):
                counts = self.rows(self.derived(Flag(Moved(PreviousWave(), ViewWave())), wave))
                self.assertEqual(want, counts[('yes', None)])

    def test_a_reading_at_the_previous_wave_counts_the_designs_marriages(self) -> None:
        for wave, want in ((2, 309), (3, 570), (4, 713)):
            with self.subTest(wave=wave):
                married = ('married',)
                flag = Flag(
                    And(
                        (
                            Not(InStates('marital_status', married, PreviousWave())),
                            InStates('marital_status', married, ViewWave()),
                        )
                    )
                )
                plan = self.derived(flag, wave, ('marital_status', wave - 1), ('marital_status', wave))
                self.assertEqual(want, self.rows(plan)[('yes', None)])

    def test_an_unknown_comparison_is_incomplete(self) -> None:
        counts = self.rows(self.derived(Flag(Moved(PreviousWave(), ViewWave())), 4))
        self.assertEqual(19_872, counts[(None, MissingReason.INCOMPLETE.value)])
        self.assertEqual(52_764, sum(counts.values()))

    def test_the_previous_wave_of_wave_one_is_refused(self) -> None:
        plan = self.derived(Flag(InStates('marital_status', ('married',), PreviousWave())), 1)
        with self.assertRaisesRegex(ValueError, 'before wave 1'):
            relation(plan, None)

    def test_an_overlap_formula_is_a_share_with_no_record_where_a_household_is_missing(self) -> None:
        formula = Formula(Overlap(HouseholdAt(PreviousWave()), HouseholdAt(ViewWave())))
        counts = self.rows(self.derived(formula, 2, kind=Kind.NUMBER), 'value IS NOT NULL, missing_reason')
        self.assertEqual(RESIDENT_IN_BOTH[(1, 2)], counts[(True, None)])
        self.assertEqual({(True, None), (False, MissingReason.NO_RECORD.value)}, set(counts))

    def test_a_relative_reading_in_a_flag_and_in_a_formula(self) -> None:
        employed = Flag(InStates('employment_status', ('employed',), ViewWave(), of=MOTHER))
        counts = self.rows(self.derived(employed, 4, ('employment_status', 4)))
        self.assertEqual(7_503, counts[('yes', None)])
        age = Formula(Reading('age', ViewWave(), of=MOTHER))
        reasons = self.rows(self.derived(age, 4, ('age', 4), kind=Kind.NUMBER), 'missing_reason')
        want = self.pids('SELECT pid FROM person_wave WHERE wave = 4 AND best_mthpid IS NULL')
        self.assertEqual(len(want), reasons[(MissingReason.NO_RELATIVE.value,)])

    def test_a_household_concept_reads_no_relative_and_no_household_pair(self) -> None:
        plan = ValuePlan(
            'x',
            4,
            Entity.HOUSEHOLD,
            Kind.CATEGORY,
            (),
            None,
            None,
            derivation=DerivedPlan(Flag(Moved(FixedWave(3), FixedWave(4))), FrozenMap()),
        )
        with self.assertRaisesRegex(ValueError, 'household concept'):
            relation(plan, None)


class RelationConceptTests(Relational):
    def plan(self, relative: Relative, wave: int) -> ValuePlan:
        return ValuePlan(
            f'{relative.value}_coresidence', wave, Entity.PERSON, Kind.CATEGORY, (), None, None, relation=relative
        )

    def counts(self, relative: Relative, wave: int) -> dict[str, int]:
        found = self.rows(self.plan(relative, wave))
        return {state if state is not None else f'missing({reason})': count for (state, reason), count in found.items()}

    def test_mother_counts_equal_the_designs_table_in_every_wave(self) -> None:
        for index, wave in enumerate(range(1, 5)):
            with self.subTest(wave=wave):
                want = {state: counts[index] for state, counts in MOTHER_COUNTS.items()}
                self.assertEqual(want, self.counts(MOTHER, wave))

    def test_partner_counts_equal_the_designs_table_in_every_wave(self) -> None:
        for index, wave in enumerate(range(1, 5)):
            with self.subTest(wave=wave):
                want = {state: counts[index] for state, counts in PARTNER_COUNTS.items() if counts[index]}
                self.assertEqual(want, self.counts(PARTNER, wave))

    def test_the_states_are_the_coresidence_vocabulary(self) -> None:
        allowed = {state.value for state in Coresidence}
        for relative in Relative:
            states = {key for key in self.counts(relative, 4) if not key.startswith('missing')}
            self.assertLessEqual(states, allowed)
        self.assertNotIn('no_partner', self.counts(MOTHER, 1))

    def test_the_sql_equals_the_reference_for_the_people_it_is_hardest_on(self) -> None:
        # Per wave: a spread of people, people whose partner is only on a non-resident roster row, and people whose
        # mother lives in another household.
        wanted = {
            'spread': 'p.pid % 97 = 0',
            'roster': """EXISTS (SELECT 1 FROM household_membership m WHERE m.wave = p.wave AND m.pid = p.pid
                AND m.r_pres <> 1 AND m.r_parhpid > 100)""",
            'elsewhere': """EXISTS (SELECT 1 FROM person_wave m WHERE m.wave = p.wave AND m.pid = p.best_mthpid
                AND m.hhid <> p.hhid AND m.is_resident AND p.is_resident)""",
        }
        sample = {
            wave: self.pids(
                '\nUNION\n'.join(
                    f'(SELECT pid FROM person_wave p WHERE wave = {wave} AND {where} ORDER BY pid LIMIT 40)'
                    for where in wanted.values()
                )
            )
            for wave in range(1, 5)
        }
        reader = DuckDbRelatives(self.survey)
        found = {pid: reader.relatives(pid) for pid in set().union(*sample.values())}
        checked = 0
        for wave, pids in sample.items():
            for relative in Relative:
                compiled = relation(self.plan(relative, wave), frozenset(pids))
                rows = self.survey.execute(
                    f'SELECT id, state, missing_reason FROM ({compiled.sql})', dict(compiled.parameters)
                ).fetchall()
                self.assertEqual(pids, {int(row[0]) for row in rows})
                for pid, state, reason in rows:
                    hhid, links = next((hhid, links) for at, hhid, links in found[pid] if at == wave)
                    link = next((link for link in links if link.relative is relative), None)
                    want = coresidence(hhid, link)
                    expected = (want.value, None) if isinstance(want, Coresidence) else (None, want)
                    self.assertEqual(expected, (state, reason), (pid, wave, relative))
                    checked += 1
        self.assertGreater(checked, 1_000)

    def test_persons_restrict_the_rows_and_values_carry_no_source(self) -> None:
        people = (310_001, 313_753, 313_768)
        known = sorted(
            self.pids(
                'SELECT pid FROM person_wave WHERE wave = 4 AND pid IN (SELECT unnest(?::BIGINT[]))', list(people)
            )
        )
        values = DuckDbConceptValues(self.survey).values(self.plan(MOTHER, 4), frozenset(people))
        self.assertEqual(known, [value.id for value in values])
        self.assertTrue(all(value.source is None and value.value is None and value.wave == 4 for value in values))
        self.assertEqual((), DuckDbConceptValues(self.survey).values(self.plan(MOTHER, 4), frozenset()))

    def test_a_relation_needs_a_person_concept_and_a_relation(self) -> None:
        household = ValuePlan('x', 4, Entity.HOUSEHOLD, Kind.CATEGORY, (), None, None, relation=MOTHER)
        with self.assertRaisesRegex(ValueError, 'person concept'):
            relation(household, None)


class SkipNullTests(Relational):
    def plan(self, skip: bool) -> ValuePlan:
        def source(column: str, skip_null: bool) -> Source:
            return Source(
                SurveyModule.ADULT,
                column,
                'enrolment',
                frozenset({-9, -8, -5, -3}),
                FrozenMap({1: 'yes', 2: 'no'}),
                FrozenMap(),
                skip_null=skip_null,
            )

        sources = (source('a_ed14cur', skip), source('a_ed15cur', False))
        return ValuePlan('currently_enrolled', 4, Entity.PERSON, Kind.CATEGORY, sources, None, None)

    def non_null_by_source(self, skip: bool) -> dict[int, int]:
        compiled = relation(self.plan(skip), None)
        rows = self.survey.execute(
            f'SELECT source, count(value) FROM ({compiled.sql}) GROUP BY source', dict(compiled.parameters)
        ).fetchall()
        return {int(source): int(count) for source, count in rows}

    def test_wave_four_reads_the_2014_and_the_2015_adult_answers(self) -> None:
        self.assertEqual({0: 3_113, 1: 7_601}, self.non_null_by_source(True))

    def test_without_skip_null_the_first_source_wins_every_adult_and_loses_the_2015_answers(self) -> None:
        self.assertEqual({0: 3_113}, self.non_null_by_source(False))

    def test_skip_null_adds_no_row(self) -> None:
        rows = {skip: self.rows(self.plan(skip), 'source') for skip in (True, False)}
        self.assertEqual(26_819, sum(rows[True].values()))
        self.assertEqual(26_819, sum(rows[False].values()))

    def test_a_recorded_2014_answer_is_never_replaced_by_the_2015_column(self) -> None:
        # skip_null moves on only past a NULL column: nobody with a 2014 answer, a missing code included, is read
        # from the 2015 column.
        compiled = relation(self.plan(True), None)
        found = self.survey.execute(
            f"""SELECT count(*) FROM ({compiled.sql}) r JOIN adult a ON a.pid = r.id AND a.wave = 4
            WHERE a.a_ed14cur IS NOT NULL AND r.source <> 0""",
            dict(compiled.parameters),
        ).fetchone()
        self.assertEqual((0,), found)
