"""Checks, grounding, the reference evaluator and inference of the rule language (docs/design/phase5.md §2, §3, §5)."""

from collections.abc import Iterator
from itertools import product
import json
from pathlib import Path
import random
import unittest

from explorer.modules.language import (
    WAVES,
    And,
    Bin,
    Bins,
    ConceptTerms,
    Entity,
    FixedWave,
    Flag,
    Formula,
    Group,
    HouseholdFacts,
    HouseholdLink,
    Inferred,
    InStates,
    Issue,
    Kind,
    Missing,
    Moved,
    Or,
    Predicate,
    ReadingKey,
    ReadingValue,
    Recode,
    Relative,
    Truth,
    ViewWave,
    check,
    derive,
    evaluate,
    ground,
    household_waves,
    infer,
    parse_definition,
    parse_rule,
    readings,
)

CASES = json.loads((Path(__file__).parent / 'fixtures' / 'rule_language_cases.json').read_text())
VOCABULARY = CASES['vocabulary']
REASONS = frozenset(VOCABULARY['missing_reasons'])
TERMS = {
    key: ConceptTerms(
        key=key,
        kind=Kind(item['kind']),
        entity=Entity(item['entity']),
        unit=item['unit'],
        states=frozenset(item['states']),
        waves=frozenset(item['waves']),
    )
    for key, item in VOCABULARY['concepts'].items()
}

type Values = dict[ReadingKey, ReadingValue]


def fixture_key(name: str) -> ReadingKey:
    """`concept@wave`, or `relative.concept@wave` for a relative reading."""
    written, wave = name.split('@')
    first, _, rest = written.partition('.')
    if rest and first in Relative.__members__.values():
        return (rest, int(wave), Relative(first))
    return (written, int(wave))


def fixture_values(values: dict[str, object]) -> Values:
    parsed: Values = {}
    for name, value in values.items():
        key = fixture_key(name)
        if isinstance(value, dict):
            parsed[key] = Missing(str(value['missing']))
        elif isinstance(value, (int, float)):
            parsed[key] = float(value)
        else:
            parsed[key] = str(value)
    return parsed


def fixture_households(case: dict[str, object]) -> HouseholdFacts | None:
    written = case.get('households')
    if not isinstance(written, dict):
        return None
    links = {
        (*link['first'], *link['second']): HouseholdLink(
            link['shared'], link['first_residents'], link['second_residents'], link['continues']
        )
        for link in written['links']
    }
    return HouseholdFacts({int(wave): hhid for wave, hhid in written['resident'].items()}, links)


def rule(text: str) -> Predicate:
    return parse_rule(text).predicate


def issues(found: tuple[Issue, ...]) -> list[dict[str, object]]:
    return [{'message': issue.message, 'path': list(issue.path or ())} for issue in found]


class FixtureCheckTest(unittest.TestCase):
    def test_checks_section(self) -> None:
        for case in CASES['checks']:
            with self.subTest(text=case['text']):
                known = {key: TERMS[key] for key in case['terms']}
                report = check(rule(case['text']), known, REASONS)
                self.assertEqual(issues(report.errors), case['errors'])
                self.assertEqual(issues(report.warnings), case['warnings'])


class FixtureEvaluationTest(unittest.TestCase):
    def test_evaluation_section(self) -> None:
        for case in CASES['evaluation']:
            with self.subTest(text=case['text'], view_wave=case['view_wave']):
                predicate = rule(case['text'])
                values = fixture_values(case['values'])
                truth = evaluate(predicate, case['view_wave'], values, fixture_households(case))
                self.assertEqual(truth, Truth(case['truth']))

    def test_grounding_agrees_on_the_fixture_values(self) -> None:
        for case in CASES['evaluation']:
            with self.subTest(text=case['text'], view_wave=case['view_wave']):
                predicate = rule(case['text'])
                values = fixture_values(case['values'])
                truth = ground_truth(predicate, case['view_wave'], values, fixture_households(case))
                self.assertEqual(truth, Truth(case['truth']))


def ground_truth(
    predicate: Predicate, view_wave: int, values: Values, households: HouseholdFacts | None = None
) -> Truth:
    grounded = ground(predicate, view_wave)
    if isinstance(grounded, bool):
        return Truth.TRUE if grounded else Truth.FALSE
    return evaluate(grounded, view_wave, values, households)


def random_values(predicate: Predicate, view_wave: int, generator: random.Random) -> Values:
    values: Values = {}
    for key in readings(predicate, view_wave):
        terms = TERMS[key[0]]
        choice = generator.random()
        if choice < 0.2:
            reasons = ('no_record', 'missing_code', 'no_relative') if len(key) == 3 else ('no_record', 'missing_code')
            values[key] = Missing(generator.choice(reasons))
        elif terms.kind is Kind.CATEGORY:
            values[key] = generator.choice(sorted(terms.states))
        else:
            values[key] = float(generator.choice((0, 1, 13, 18, 19, 40, 65, 500, 2500, 6000)))
    return values


def random_households(generator: random.Random) -> HouseholdFacts:
    """Resident in some waves, with a link (continuing or not) between some pairs of those households."""
    resident = {wave: wave * 100 + generator.randint(1, 2) for wave in WAVES if generator.random() < 0.75}
    links: dict[tuple[int, int, int, int], HouseholdLink] = {}
    for first, second in product(sorted(resident), repeat=2):
        if first < second and generator.random() < 0.6:
            first_residents, second_residents = generator.randint(1, 6), generator.randint(1, 6)
            shared = generator.randint(1, min(first_residents, second_residents))
            link = HouseholdLink(shared, first_residents, second_residents, generator.random() < 0.5)
            links[(first, resident[first], second, resident[second])] = link
    return HouseholdFacts(resident, links)


def checked_rules() -> Iterator[Predicate]:
    """The fixture rules that check without errors against the vocabulary, so they can be evaluated."""
    for case in [*CASES['expressions'], *CASES['checks'], *CASES['evaluation']]:
        predicate = parse_rule(case['text']).predicate
        if not check(predicate, TERMS, REASONS).errors:
            yield predicate


class GroundingTest(unittest.TestCase):
    def test_grounding_is_exact(self) -> None:
        """`evaluate(ground(p, w), w, v) == evaluate(p, w, v)` over the fixture rules and random values."""
        generator = random.Random(5)
        predicates = list(checked_rules())
        self.assertGreater(len(predicates), 40)
        for predicate in predicates:
            for view_wave in WAVES:
                for _ in range(25):
                    values = random_values(predicate, view_wave, generator)
                    households = random_households(generator)
                    with self.subTest(predicate=predicate, view_wave=view_wave, values=values, households=households):
                        self.assertEqual(
                            ground_truth(predicate, view_wave, values, households),
                            evaluate(predicate, view_wave, values, households),
                        )

    def test_constants_fold(self) -> None:
        self.assertIs(ground(rule('exists wave view < a: gender@a = female'), 4), False)
        self.assertIs(ground(rule('every wave view < a: gender@a = female'), 4), True)
        self.assertIs(ground(rule('gender = male or (every wave view < a: gender@a = female)'), 4), True)
        self.assertEqual(
            ground(rule('gender = male and (every wave view < a: gender@a = female)'), 4),
            InStates('gender', ('male',), ViewWave()),
        )

    def test_readings_of_observed_waves_cover_every_wave(self) -> None:
        self.assertEqual(
            readings(rule('marital_status@first = married and age >= 18'), 2),
            frozenset({('marital_status', wave) for wave in WAVES} | {('age', 2)}),
        )

    def test_readings_follow_the_assignments(self) -> None:
        self.assertEqual(
            readings(rule('exists waves a -> b: employment_status@a != employment_status@b'), 1),
            frozenset({('employment_status', wave) for wave in WAVES}),
        )
        self.assertEqual(readings(rule('exists wave view < a: gender@a = female'), 4), frozenset())


TRUTH_OF = {'s': Truth.TRUE, 't': Truth.FALSE}


class KleeneTest(unittest.TestCase):
    def per_wave(self) -> Iterator[tuple[tuple[ReadingValue, ...], Values]]:
        for row in product(('s', 't', Missing('no_record')), repeat=len(WAVES)):
            yield row, {('x', wave): value for wave, value in zip(WAVES, row, strict=True)}

    def test_exists_is_kleene_or_and_every_is_kleene_and(self) -> None:
        for row, values in self.per_wave():
            truths = [TRUTH_OF[value] if isinstance(value, str) else Truth.UNKNOWN for value in row]
            any_true = Truth.TRUE if Truth.TRUE in truths else Truth.UNKNOWN if Truth.UNKNOWN in truths else Truth.FALSE
            all_true = (
                Truth.FALSE if Truth.FALSE in truths else Truth.UNKNOWN if Truth.UNKNOWN in truths else Truth.TRUE
            )
            with self.subTest(row=row):
                self.assertEqual(evaluate(rule('exists wave a: x@a = s'), 1, values), any_true)
                self.assertEqual(evaluate(rule('every wave a: x@a = s'), 1, values), all_true)
                self.assertEqual(
                    evaluate(rule('not (every wave a: x@a = s)'), 1, values),
                    evaluate(rule('exists wave a: not x@a = s'), 1, values),
                )

    def test_a_gap_is_never_a_change(self) -> None:
        changed = rule('exists waves a -> b: x@a != x@b')
        gap = Missing('no_record')
        self.assertEqual(
            evaluate(changed, 1, {('x', 1): 's', ('x', 2): gap, ('x', 3): 't', ('x', 4): 't'}), Truth.UNKNOWN
        )
        self.assertEqual(
            evaluate(changed, 1, {('x', 1): 's', ('x', 2): gap, ('x', 3): gap, ('x', 4): gap}), Truth.UNKNOWN
        )
        self.assertEqual(
            evaluate(changed, 1, {('x', 1): 's', ('x', 2): 's', ('x', 3): 's', ('x', 4): 's'}), Truth.FALSE
        )
        self.assertEqual(evaluate(changed, 1, {('x', 1): 's', ('x', 2): gap, ('x', 3): 's', ('x', 4): 't'}), Truth.TRUE)

    def test_empty_domains(self) -> None:
        values: Values = {}
        self.assertEqual(evaluate(rule('exists wave view < a: x@a = s'), 4, values), Truth.FALSE)
        self.assertEqual(evaluate(rule('every wave view < a: x@a = s'), 4, values), Truth.TRUE)
        report = check(rule('every wave view < a: gender@a = female'), TERMS, REASONS)
        self.assertEqual(report.errors, ())
        self.assertEqual(
            [issue.message for issue in report.warnings],
            [
                'with view wave 4, nothing comes after it, so this every is TRUE',
                "people with no record in some wave are not selected; add 'or gender@a is missing(no_record)' to allow "
                'gaps',
            ],
        )


def terms_of(*keys: str) -> dict[str, ConceptTerms]:
    return {key: TERMS[key] for key in keys}


class InferenceTest(unittest.TestCase):
    def inferred(self, text: str) -> Inferred:
        found, report = infer(parse_definition(text).definition, TERMS, REASONS)
        self.assertEqual(report.errors, ())
        assert found is not None
        return found

    def error(self, text: str) -> list[str]:
        found, report = infer(parse_definition(text).definition, TERMS, REASONS)
        self.assertIsNone(found)
        return [issue.message for issue in report.errors]

    def test_formula_kind_and_unit(self) -> None:
        rows = (
            ('household_income / household_size', Kind.MONEY, 'rand per month / people', Entity.HOUSEHOLD),
            ('household_income * 12', Kind.MONEY, 'rand per month', Entity.HOUSEHOLD),
            ('monthly_earnings / household_income', Kind.NUMBER, '', Entity.PERSON),
            ('age * age', Kind.NUMBER, 'years \N{MULTIPLICATION SIGN} years', Entity.PERSON),
            ('round(monthly_earnings, 0)', Kind.MONEY, 'rand per month', Entity.PERSON),
            ('max(monthly_earnings, 1000)', Kind.MONEY, 'rand per month', Entity.PERSON),
            ('count(members where age < 15)', Kind.NUMBER, 'people', Entity.HOUSEHOLD),
            ('sum(members, monthly_earnings)', Kind.MONEY, 'rand per month', Entity.HOUSEHOLD),
        )
        for text, kind, unit, entity in rows:
            with self.subTest(text=text):
                found = self.inferred(text)
                self.assertEqual((found.kind, found.unit, found.entity, found.states), (kind, unit, entity, ()))

    def test_units_must_agree_for_sums(self) -> None:
        self.assertEqual(
            self.error('household_income + net_worth'),
            ['household_income (rand per month) and net_worth (rand) have different units'],
        )
        self.assertEqual(self.error('gender + 1')[0][:6], 'gender')

    def test_waves_are_where_every_view_wave_reading_is_collected(self) -> None:
        self.assertEqual(self.inferred('weekly_work_hours * 4').waves, frozenset({2, 3}))
        self.assertEqual(self.inferred('weekly_work_hours@2 * 4').waves, frozenset(WAVES))
        self.assertEqual(self.inferred('weekly_work_hours > 40').waves, frozenset({2, 3}))

    def test_flag(self) -> None:
        found = self.inferred('age >= 18 and employment_status = employed')
        self.assertEqual(
            found, Inferred(Kind.CATEGORY, '', Entity.PERSON, (('yes', 'yes'), ('no', 'no')), frozenset(WAVES))
        )

    def test_recode(self) -> None:
        text = (
            'recode marital_status:\n  partnered "With a partner" = {married, living_with_partner}\n'
            '  single = {never_married, widowed, divorced_separated}'
        )
        found = self.inferred(text)
        self.assertEqual(found.states, (('partnered', 'With a partner'), ('single', 'single')))
        self.assertEqual(found.entity, Entity.PERSON)
        self.assertEqual(
            self.error('recode marital_status:\n  partnered = {married, living_with_partner}\n  drop {widowed}'),
            ['marital_status states not assigned to a group or drop: divorced_separated, never_married'],
        )

    def test_bins(self) -> None:
        found = self.inferred('bins age:\n  child = ..<15\n  working = 15..<65\n  older = 65..')
        self.assertEqual(found.states, (('child', 'child'), ('working', 'working'), ('older', 'older')))
        self.assertEqual(
            self.error('bins age:\n  child = ..15\n  working = 15..<65'),
            ["bins 'child' and 'working' overlap or are out of order"],
        )


class DeriveTest(unittest.TestCase):
    def test_flag_values(self) -> None:
        flag = Flag(rule('age >= 18'))
        self.assertEqual(derive(flag, 1, {('age', 1): 20.0}), 'yes')
        self.assertEqual(derive(flag, 1, {('age', 1): 10.0}), 'no')
        self.assertEqual(derive(flag, 1, {('age', 1): Missing('no_record')}), Missing('incomplete'))

    def test_recode_and_bins(self) -> None:
        recode = Recode('x', (Group('a', None, ('s',)),), ('t',))
        self.assertEqual(derive(recode, 2, {('x', 2): 's'}), 'a')
        self.assertEqual(derive(recode, 2, {('x', 2): 't'}), Missing('unmapped'))
        self.assertEqual(derive(recode, 2, {('x', 2): Missing('no_record')}), Missing('no_record'))
        bins = Bins('n', (Bin('low', None, 0, 10, False), Bin('high', None, 10, 20, True)))
        self.assertEqual(derive(bins, 1, {('n', 1): 10.0}), 'high')
        self.assertEqual(derive(bins, 1, {('n', 1): 20.0}), 'high')
        self.assertEqual(derive(bins, 1, {('n', 1): 25.0}), Missing('out_of_range'))

    def test_formulas(self) -> None:
        ratio = parse_definition('a / b').definition
        assert isinstance(ratio, Formula)
        self.assertEqual(derive(ratio, 1, {('a', 1): 3.0, ('b', 1): 2.0}), 1.5)
        self.assertEqual(derive(ratio, 1, {('a', 1): 3.0, ('b', 1): 0.0}), Missing('out_of_range'))
        self.assertEqual(derive(ratio, 1, {('a', 1): Missing('no_record'), ('b', 1): 0.0}), Missing('no_record'))
        rounded = parse_definition('round(a, 0)').definition
        self.assertEqual(derive(rounded, 1, {('a', 1): 2.5}), 3.0)
        self.assertEqual(derive(rounded, 1, {('a', 1): -2.5}), -3.0)

    def test_member_aggregates(self) -> None:
        members = ({('age', 1): 10.0}, {('age', 1): 40.0}, {('age', 1): 70.0})
        count = parse_definition('count(members where age < 15)').definition
        self.assertEqual(derive(count, 1, {}, members), 1.0)
        mean = parse_definition('mean(members, age)').definition
        self.assertEqual(derive(mean, 1, {}, members), 40.0)
        self.assertEqual(derive(mean, 1, {}, ()), Missing('incomplete'))
        self.assertEqual(derive(count, 1, {}, ({('age', 1): Missing('no_record')},)), Missing('incomplete'))


if __name__ == '__main__':
    unittest.main()


FACTS = HouseholdFacts(
    {1: 101, 2: 201, 3: 301},
    {
        (1, 101, 2, 201): HouseholdLink(4, 5, 4, True),
        (2, 201, 3, 301): HouseholdLink(1, 4, 3, False),
    },
)


class RelationalTest(unittest.TestCase):
    """docs/design/phase6.md §2.3–§2.6 beyond the fixture rows."""

    def messages(
        self, text: str, *, definition: bool = False
    ) -> tuple[list[dict[str, object]], list[dict[str, object]]]:
        parsed = parse_definition(text).definition if definition else None
        predicate = parsed.predicate if isinstance(parsed, Flag) else rule(text)
        report = check(predicate, TERMS, REASONS, definition=definition)
        return issues(report.errors), issues(report.warnings)

    def test_previous_is_checked_in_rules_and_allowed_in_definitions(self) -> None:
        message = (
            'previous is for concept definitions; in a rule write the wave (marital_status@1) '
            'or use exists waves a -> b'
        )
        self.assertEqual(self.messages('age >= 18 and moved(previous, view)')[0], [{'message': message, 'path': [1]}])
        self.assertEqual(self.messages('moved(previous, view)', definition=True), ([], []))
        self.assertEqual(self.messages('marital_status@previous = married', definition=True), ([], []))

    def test_relative_checks(self) -> None:
        errors, _ = self.messages('count(members where mother.age > 40) > 1', definition=True)
        self.assertEqual(errors, [{'message': "a relative can't be read inside members(…)", 'path': [0]}])
        self.assertEqual(
            self.messages('partner.age@2 > 40 and partner.age@4 > 40')[1],
            [
                {
                    'message': 'partner is often unrecorded in waves 2 and 3 (about 26,000 people a wave), so most '
                    'readings there are missing',
                    'path': [0, 0],
                }
            ],
        )
        self.assertEqual(self.messages('mother.age > partner.age')[0], [])

    def test_unbound_household_waves(self) -> None:
        message = "wave variable 'a' is not bound by exists or every"
        self.assertEqual(self.messages('moved(a, 2)')[0], [{'message': message, 'path': []}])
        self.assertEqual(
            self.messages('resident_overlap(household@a, household) < 0.5')[0], [{'message': message, 'path': [0]}]
        )
        self.assertEqual(self.messages('exists waves a -> b: moved(a, b)'), ([], []))

    def test_household_waves_count_towards_the_reading_cap(self) -> None:
        keys = ('marital_status', 'employment_status', 'gender', 'age', 'household_income', 'household_size')
        keys += ('net_worth', 'monthly_earnings')
        conditions = ' or '.join(f'{key}@{wave} is missing' for key in keys for wave in WAVES)
        self.assertEqual(self.messages(f'({conditions})')[0], [])
        errors, _ = self.messages(f'({conditions}) and moved(1, 2)')
        self.assertEqual(
            errors, [{'message': 'the rule reads 34 values for view wave 1; at most 32 are allowed', 'path': []}]
        )

    def test_moved_is_symmetric_and_kleene(self) -> None:
        for first, second in product(range(1, 5), repeat=2):
            with self.subTest(first=first, second=second):
                forward = evaluate(rule(f'moved({first}, {second})'), 4, {}, FACTS)
                self.assertEqual(forward, evaluate(rule(f'moved({second}, {first})'), 4, {}, FACTS))
        self.assertEqual(evaluate(rule('moved(1, 2)'), 4, {}, FACTS), Truth.FALSE)
        self.assertEqual(evaluate(rule('moved(1, 3)'), 4, {}, FACTS), Truth.TRUE)  # no link: shares nobody
        self.assertEqual(evaluate(rule('moved(3, 4)'), 4, {}, FACTS), Truth.UNKNOWN)
        self.assertEqual(evaluate(rule('moved(4, 4)'), 4, {}, FACTS), Truth.FALSE)
        with self.assertRaises(ValueError):
            evaluate(rule('moved(1, 2)'), 4, {})

    def test_overlap_orientation(self) -> None:
        values: Values = {}
        self.assertEqual(
            evaluate(rule('resident_overlap(household@1, household@2) = 0.8'), 4, values, FACTS), Truth.TRUE
        )
        self.assertEqual(evaluate(rule('resident_overlap(household@2, household@1) = 1'), 4, values, FACTS), Truth.TRUE)
        self.assertEqual(evaluate(rule('resident_overlap(household@3, household@1) = 0'), 4, values, FACTS), Truth.TRUE)
        self.assertEqual(
            evaluate(rule('resident_overlap(household, household@1) = 0'), 4, values, FACTS), Truth.UNKNOWN
        )

    def test_relative_readings_are_their_own_values(self) -> None:
        values: Values = {('age', 2): 30.0, ('age', 2, Relative.MOTHER): Missing('no_relative')}
        self.assertEqual(evaluate(rule('age >= 30 and mother.age is missing(no_relative)'), 2, values), Truth.TRUE)
        self.assertEqual(evaluate(rule('mother.age is missing(no_record)'), 2, values), Truth.FALSE)
        self.assertEqual(
            readings(rule('mother.age > 40 and age@1 < partner.age@first'), 2),
            frozenset({('age', 2, Relative.MOTHER), ('age', 1)} | {('age', wave, Relative.PARTNER) for wave in WAVES}),
        )

    def test_grounding_of_households_and_previous(self) -> None:
        self.assertIs(ground(rule('moved(2, 2)'), 1), False)
        self.assertEqual(
            ground(rule('exists wave a: moved(a, view)'), 2),
            Or(tuple(Moved(FixedWave(wave), ViewWave()) for wave in (1, 3, 4))),
        )
        predicate = parse_definition('moved(previous, view) and marital_status@previous = married').definition
        assert isinstance(predicate, Flag)
        self.assertEqual(
            ground(predicate.predicate, 3),
            And((Moved(FixedWave(2), ViewWave()), InStates('marital_status', ('married',), FixedWave(2)))),
        )
        self.assertEqual(ground(predicate.predicate, 1), predicate.predicate)
        self.assertEqual(readings(predicate.predicate, 3), frozenset({('marital_status', 2)}))
        self.assertEqual(household_waves(predicate.predicate, 3), frozenset({2, 3}))
        self.assertEqual(readings(predicate.predicate, 1), frozenset())
        self.assertEqual(household_waves(predicate.predicate, 1), frozenset({1}))
        self.assertEqual(
            household_waves(rule('exists waves a < b: resident_overlap(household@a, household@b) < 1'), 4),
            frozenset(WAVES),
        )

    def test_previous_in_a_definition(self) -> None:
        definition = parse_definition('marital_status@previous != married and marital_status = married').definition
        values: Values = {('marital_status', 1): 'never_married', ('marital_status', 2): 'married'}
        self.assertEqual(derive(definition, 2, values), 'yes')
        gap: Values = {('marital_status', 1): Missing('no_record'), ('marital_status', 2): 'married'}
        self.assertEqual(derive(definition, 2, gap), Missing('incomplete'))
        moved = parse_definition('moved(previous, view)').definition
        self.assertEqual(derive(moved, 3, {}, households=FACTS), 'yes')
        self.assertEqual(derive(moved, 2, {}, households=FACTS), 'no')
        self.assertEqual(derive(moved, 1, {}, households=FACTS), Missing('incomplete'))

    def test_inference_of_previous_waves(self) -> None:
        terms = TERMS
        rows = (
            ('moved(previous, view)', frozenset({2, 3, 4}), Entity.PERSON),
            ('marital_status@previous != married and marital_status = married', frozenset({2, 3, 4}), Entity.PERSON),
            ('weekly_work_hours@previous > 40', frozenset({3, 4}), Entity.PERSON),
            ('household_size@previous < household_size', frozenset({2, 3, 4}), Entity.HOUSEHOLD),
            ('mother.household_size > 4', frozenset(WAVES), Entity.PERSON),
            ('resident_overlap(household@previous, household)', frozenset({2, 3, 4}), Entity.PERSON),
        )
        for text, waves, entity in rows:
            with self.subTest(text=text):
                found, report = infer(parse_definition(text).definition, terms, REASONS)
                self.assertEqual(report.errors, ())
                assert found is not None
                self.assertEqual((found.waves, found.entity), (waves, entity))
        found, _ = infer(parse_definition('resident_overlap(household@previous, household)').definition, terms, REASONS)
        assert found is not None
        self.assertEqual((found.kind, found.unit), (Kind.NUMBER, ''))
