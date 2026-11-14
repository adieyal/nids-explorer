"""Static checks of a predicate against the concepts it names (docs/adr/0004-predicates-three-valued-logic.md,
docs/design/phase5.md §2.3); user mistakes are reported, never raised."""

from __future__ import annotations

from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import assert_never

from .compact import format_number
from .formatting import format_binding
from .grounding import assignments, ground, household_waves, readings
from .spans import Path
from .tree import (
    WAVES,
    And,
    Arithmetic,
    Call,
    Compare,
    Every,
    Exists,
    FixedWave,
    Function,
    InRange,
    InStates,
    IsMissing,
    Members,
    Moved,
    Not,
    Number,
    ObservedWave,
    Or,
    Order,
    Overlap,
    Predicate,
    PreviousWave,
    Reading,
    Relation,
    Relative,
    Value,
    ViewWave,
    WaveOrder,
    WaveRef,
    WaveVar,
    conditions,
    household_terms,
)

MAX_CONDITIONS = 64
"""Conditions as written, before grounding."""
MAX_GROUND_CONDITIONS = 256
MAX_READINGS = 32
MAX_QUANTIFIER_VARIABLES = 3
MAX_RULE_VARIABLES = 4
MAX_NESTING = 2
PREVIOUS_IN_RULE = (
    'previous is for concept definitions; in a rule write the wave (marital_status@1) or use exists waves a -> b'
)
PARTNER_SPARSE_WAVES = frozenset((2, 3))
PARTNER_SPARSE = (
    'partner is often unrecorded in waves 2 and 3 (about 26,000 people a wave), so most readings there are missing'
)
RELATIVE_IN_MEMBERS = "a relative can't be read inside members(…)"


class Kind(StrEnum):
    CATEGORY = 'category'
    NUMBER = 'number'
    MONEY = 'money'


class Entity(StrEnum):
    PERSON = 'person'
    HOUSEHOLD = 'household'


@dataclass(frozen=True)
class ConceptTerms:
    """What checks need to know about a concept, kept free of the concept module's binding details."""

    key: str
    kind: Kind
    entity: Entity
    unit: str
    states: frozenset[str]
    waves: frozenset[int]


@dataclass(frozen=True)
class Issue:
    """`path` locates the node in the predicate (docs/design/phase5.md §1.6), `None` for the rule as a whole."""

    concept: str | None
    message: str
    path: Path | None = None


@dataclass(frozen=True)
class ValidationReport:
    errors: tuple[Issue, ...]
    warnings: tuple[Issue, ...]


@dataclass(frozen=True)
class _Side:
    """What a comparison side is: a category reading of `concept`, or a number; `constant` when it reads nothing."""

    concept: str | None
    constant: bool


def check(
    predicate: Predicate,
    concepts: Mapping[str, ConceptTerms],
    missing_reasons: frozenset[str],
    *,
    definition: bool = False,
) -> ValidationReport:
    """`concepts` holds every known concept the predicate names; a key absent from it is an unknown concept.
    `definition` checks a derived concept's flag, where member aggregates are allowed."""
    checker = _Checker(concepts, missing_reasons, definition)
    if sum(1 for _ in conditions(predicate)) > MAX_CONDITIONS:
        checker.errors.append(Issue(None, f'a rule may hold at most {MAX_CONDITIONS} conditions'))
    checker.visit(predicate, (), frozenset(), 0)
    variables = sum(len(quantifier.variables) for quantifier in _quantifiers(predicate))
    if variables > MAX_RULE_VARIABLES:
        checker.errors.append(Issue(None, f'a rule binds at most {MAX_RULE_VARIABLES} wave variables', ()))
    if not checker.errors:
        checker.caps(predicate)
    return ValidationReport(tuple(checker.errors), tuple(checker.warnings))


def check_value(
    value: Value, concepts: Mapping[str, ConceptTerms], missing_reasons: frozenset[str]
) -> ValidationReport:
    """Check a derived concept's formula: its readings, waves, arithmetic and member aggregates."""
    checker = _Checker(concepts, missing_reasons, definition=True)
    checker.side(value, (), frozenset())
    return ValidationReport(tuple(checker.errors), tuple(checker.warnings))


class _Checker:
    def __init__(self, concepts: Mapping[str, ConceptTerms], missing_reasons: frozenset[str], definition: bool) -> None:
        self.concepts = concepts
        self.missing_reasons = missing_reasons
        self.definition = definition
        self.errors: list[Issue] = []
        self.warnings: list[Issue] = []

    def error(self, concept: str | None, message: str, path: Path) -> None:
        self.errors.append(Issue(concept, message, path))

    def visit(self, node: Predicate, path: Path, bound: frozenset[str], nesting: int) -> None:
        match node:
            case And(children) | Or(children):
                if not children:
                    word = 'an AND' if isinstance(node, And) else 'an OR'
                    self.error(None, f'{word} needs at least one condition', path)
                for index, child in enumerate(children):
                    self.visit(child, (*path, index), bound, nesting)
            case Not(child):
                self.visit(child, (*path, 0), bound, nesting)
            case InStates(key, states, at):
                terms = self.terms(key, at, path, bound, node.of)
                if terms is None:
                    return
                if terms.kind is not Kind.CATEGORY:
                    self.error(key, f'{key} is not a category concept; filter it by range', path)
                    return
                for state in states:
                    if state not in terms.states:
                        self.error(key, f'{key} has no state {state!r}', path)
            case InRange(key, minimum, maximum, _, at):
                if minimum is not None and maximum is not None and minimum > maximum:
                    low, high = format_number(minimum), format_number(maximum)
                    self.error(key, f'{key} range minimum {low} is above maximum {high}', path)
                terms = self.terms(key, at, path, bound, node.of)
                if terms is not None and terms.kind is Kind.CATEGORY:
                    self.error(key, f'{key} is a category concept; filter it by states', path)
            case IsMissing(key, reasons, at):
                for reason in reasons:
                    if reason not in self.missing_reasons:
                        self.error(key, f'{reason!r} is not a missing reason', path)
                self.terms(key, at, path, bound, node.of)
            case Compare(left, relation, right):
                self.compare(left, relation, right, path, bound)
            case Exists(variables, constraints, body) | Every(variables, constraints, body):
                self.quantifier(node, variables, constraints, body, path, bound, nesting)
            case Moved(first, second):
                self.wave(None, first, path, bound)
                self.wave(None, second, path, bound)
                if isinstance(first, FixedWave) and first == second:
                    self.warnings.append(
                        Issue(
                            None,
                            f'moved({first.number}, {first.number}) compares a household with itself and is always '
                            'false',
                            path,
                        )
                    )
            case _:
                assert_never(node)

    def wave(self, key: str | None, at: WaveRef, path: Path, bound: frozenset[str]) -> int | None:
        """Check a wave reference; the fixed wave it names, if any."""
        match at:
            case ViewWave() | ObservedWave():
                return None
            case FixedWave(number):
                if number not in WAVES:
                    self.error(key, f'wave {number} does not exist; waves run {WAVES[0]} to {WAVES[-1]}', path)
                return number
            case WaveVar(name):
                if name not in bound:
                    self.error(key, f'wave variable {name!r} is not bound by exists or every', path)
                return None
            case PreviousWave():
                if not self.definition:
                    self.error(key, PREVIOUS_IN_RULE, path)
                return None
            case _:
                assert_never(at)

    def terms(
        self, key: str, at: WaveRef, path: Path, bound: frozenset[str], of: Relative | None
    ) -> ConceptTerms | None:
        """Check the wave reference and look the concept up, recording any issue."""
        wave = self.wave(key, at, path, bound)
        terms = self.concepts.get(key)
        if terms is None:
            self.error(key, f'no concept is called {key!r}', path)
            return None
        if wave in WAVES and wave not in terms.waves:
            self.warnings.append(
                Issue(key, f'{key} is not collected in wave {wave}, so every value there is missing', path)
            )
        if of is Relative.PARTNER and wave in PARTNER_SPARSE_WAVES:
            self.warnings.append(Issue(key, PARTNER_SPARSE, path))
        return terms

    def compare(self, left: Value, relation: Relation, right: Value, path: Path, bound: frozenset[str]) -> None:
        misplaced = self.misplaced_wave(left, relation, right)
        if misplaced is not None:
            self.error(left.concept if isinstance(left, Reading) else None, misplaced, path)
            return
        sides = (self.side(left, (*path, 0), bound), self.side(right, (*path, 1), bound))
        first, second = sides
        if first is None or second is None:
            return
        if first.constant and second.constant:
            self.error(None, 'both sides of the comparison are constant', path)
            return
        categories = [side.concept for side in (first, second) if side.concept is not None]
        if len(categories) == 1:
            other = right if first.concept is not None else left
            name = other.concept if isinstance(other, Reading) else 'the other side'
            self.error(
                categories[0], f"{categories[0]} is a category and {name} is a number, so they can't be compared", path
            )
        elif len(categories) == 2 and categories[0] != categories[1]:
            message = f"{categories[0]} and {categories[1]} have different states, so they can't be compared"
            self.error(categories[0], message, path)
        elif categories and relation not in (Relation.EQUAL, Relation.NOT_EQUAL):
            self.error(categories[0], f'{categories[0]} is a category; compare it with = or != only', path)

    def misplaced_wave(self, left: Value, relation: Relation, right: Value) -> str | None:
        """`employment_status = employed@2`: a state written as a reading of an unknown concept, with the wave."""
        if relation not in (Relation.EQUAL, Relation.NOT_EQUAL) or not isinstance(left, Reading):
            return None
        if not isinstance(right, Reading) or right.concept in self.concepts:
            return None
        terms = self.concepts.get(left.concept)
        if terms is None or terms.kind is not Kind.CATEGORY or right.concept not in terms.states:
            return None
        if not isinstance(left.at, ViewWave):
            return None
        wave = format_binding_term(right.at)
        prefix = '' if left.of is None else f'{left.of.value}.'
        return f'a wave goes on the reading: {prefix}{left.concept}@{wave} {relation.value} {right.concept}'

    def side(self, value: Value, path: Path, bound: frozenset[str]) -> _Side | None:
        """`None` when the side is already wrong (an error is recorded) or unknown."""
        match value:
            case Reading(key, at):
                terms = self.terms(key, at, path, bound, value.of)
                if terms is None:
                    return None
                return _Side(key if terms.kind is Kind.CATEGORY else None, False)
            case Number():
                return _Side(None, True)
            case Arithmetic(_, left, right):
                operands = [self.side(left, (*path, 0), bound), self.side(right, (*path, 1), bound)]
                return self.numeric(operands, path)
            case Call(function, arguments):
                operands = [self.side(argument, (*path, index), bound) for index, argument in enumerate(arguments)]
                if function is Function.ROUND and len(arguments) == 2:
                    digits = arguments[1]
                    if not isinstance(digits, Number) or not digits.value.is_integer() or not 0 <= digits.value <= 6:
                        self.error(None, 'round takes 0 to 6 digits', path)
                        return None
                    operands = operands[:1]
                return self.numeric(operands, path)
            case Members(_, where, of):
                if not self.definition:
                    self.error(None, 'save count(members …) as a derived concept and use it here', path)
                    return None
                return self.members(where, of, path)
            case Overlap(first, second):
                self.wave(None, first.at, path, bound)
                self.wave(None, second.at, path, bound)
                return _Side(None, False)
            case _:
                assert_never(value)

    def numeric(self, operands: list[_Side | None], path: Path) -> _Side | None:
        if any(operand is None for operand in operands):
            return None
        categories = [operand.concept for operand in operands if operand is not None and operand.concept is not None]
        if categories:
            self.error(categories[0], f'{categories[0]} is a category; arithmetic needs numbers', path)
            return None
        return _Side(None, all(operand is not None and operand.constant for operand in operands))

    def members(self, where: Predicate | None, of: Value | None, path: Path) -> _Side | None:
        """Inside an aggregate each member is read at the aggregate's wave: no quantifiers or wave references."""
        nested: list[Predicate] = [] if where is None else [where]
        inside: list[Reading] = []
        if where is not None:
            inside.extend(reading for condition in conditions(where) for reading in _condition_readings(condition))
        if of is not None:
            inside.extend(_readings_in(of))
            nested.extend(_member_predicates(of))
        if any(isinstance(node, Exists | Every) for predicate in nested for node in _nodes(predicate)):
            self.error(None, "a quantifier can't be used inside members(…)", path)
            return None
        if any(reading.of is not None for reading in inside):
            self.error(None, RELATIVE_IN_MEMBERS, path)
            return None
        if any(not isinstance(reading.at, ViewWave) for reading in inside):
            self.error(None, 'members(…) reads each member in the same wave; remove the wave', path)
            return None
        before = len(self.errors)
        if where is not None:
            self.visit(where, (*path, 0), frozenset(), 0)
        if of is not None:
            side = self.side(of, (*path, 0), frozenset())
            if side is not None and side.concept is not None:
                self.error(side.concept, f'{side.concept} is a category; arithmetic needs numbers', path)
        return None if len(self.errors) > before else _Side(None, False)

    def quantifier(
        self,
        node: Exists | Every,
        variables: tuple[str, ...],
        constraints: tuple[WaveOrder, ...],
        body: Predicate,
        path: Path,
        bound: frozenset[str],
        nesting: int,
    ) -> None:
        keyword = 'exists' if isinstance(node, Exists) else 'every'
        if nesting + 1 > MAX_NESTING:
            self.error(None, f'quantifiers nest at most {MAX_NESTING} deep', path)
        if len(variables) > MAX_QUANTIFIER_VARIABLES:
            self.error(None, f'a quantifier binds at most {MAX_QUANTIFIER_VARIABLES} wave variables', path)
        seen: set[str] = set()
        for name in variables:
            if name in bound or name in seen:
                self.error(None, f'wave variable {name!r} is already bound', path)
            seen.add(name)
        inner = bound | seen
        structural = len(self.errors)
        for constraint in constraints:
            for term in (constraint.left, constraint.right):
                if isinstance(term, WaveVar) and term.name not in inner:
                    self.error(None, f'wave variable {term.name!r} is not bound by exists or every', path)
                if isinstance(term, FixedWave) and term.number not in WAVES:
                    message = f'wave {term.number} does not exist; waves run {WAVES[0]} to {WAVES[-1]}'
                    self.error(None, message, path)
            if (
                constraint.order is Order.NEXT
                and isinstance(constraint.left, FixedWave)
                and isinstance(constraint.right, FixedWave)
                and constraint.right.number != constraint.left.number + 1
            ):
                left, right = constraint.left.number, constraint.right.number
                self.error(None, f"'{left} -> {right}' joins two waves that aren't adjacent", path)
        if len(self.errors) == structural and len(variables) <= MAX_QUANTIFIER_VARIABLES:
            self.satisfiable(keyword, variables, constraints, bound, path)
        read = set(_variables_read(body))
        for name in variables:
            if name not in read:
                self.warnings.append(Issue(None, f'wave variable {name!r} is never read', path))
        if isinstance(node, Every) and not any(isinstance(item, IsMissing) for item in conditions(body)):
            concept = next(iter(_concepts_in_order(body)), 'x')
            variable = variables[0] if variables else 'w'
            self.warnings.append(
                Issue(
                    concept,
                    'people with no record in some wave are not selected; '
                    f"add 'or {concept}@{variable} is missing(no_record)' to allow gaps",
                    path,
                )
            )
        self.visit(body, (*path, 0), inner, nesting + 1)

    def satisfiable(
        self,
        keyword: str,
        variables: tuple[str, ...],
        constraints: tuple[WaveOrder, ...],
        bound: frozenset[str],
        path: Path,
    ) -> None:
        """Error when no view wave lets any assignment satisfy the constraints; warning when some view wave can't.
        Outer variables may take any wave."""
        outer = sorted(
            {
                term.name
                for item in constraints
                for term in (item.left, item.right)
                if isinstance(term, WaveVar) and term.name in bound
            }
        )
        failing: list[int] = []
        for view_wave in WAVES:
            if next(assignments((*outer, *variables), constraints, view_wave, {}), None) is None:
                failing.append(view_wave)
        if not failing:
            return
        binding = format_binding(variables, constraints)
        if len(failing) == len(WAVES):
            self.error(None, f'no waves satisfy {binding!r}', path)
            return
        sides = {
            side
            for item in constraints
            for side, term in (('left', item.left), ('right', item.right))
            if isinstance(term, ViewWave)
        }
        waves = _listed(failing)
        result = 'FALSE' if keyword == 'exists' else 'TRUE'
        if sides == {'left'}:
            reason = 'nothing comes after it'
        elif sides == {'right'}:
            reason = 'nothing comes before it'
        else:
            reason = f'no waves satisfy {binding!r}'
        self.warnings.append(Issue(None, f'with view wave {waves}, {reason}, so this {keyword} is {result}', path))

    def caps(self, predicate: Predicate) -> None:
        """The ground rule's size for each view wave (docs/design/phase5.md §2.3); the first wave over each cap."""
        condition_error: Issue | None = None
        reading_error: Issue | None = None
        for view_wave in WAVES:
            grounded = ground(predicate, view_wave)
            if isinstance(grounded, bool):
                continue
            count = sum(1 for _ in conditions(grounded))
            if condition_error is None and count > MAX_GROUND_CONDITIONS:
                condition_error = Issue(
                    None,
                    f'the rule expands to {count} conditions for view wave {view_wave}; '
                    f'at most {MAX_GROUND_CONDITIONS} are allowed',
                    (),
                )
            read = len(readings(grounded, view_wave)) + len(household_waves(grounded, view_wave))
            if reading_error is None and read > MAX_READINGS:
                reading_error = Issue(
                    None,
                    f'the rule reads {read} values for view wave {view_wave}; at most {MAX_READINGS} are allowed',
                    (),
                )
        self.errors.extend(issue for issue in (condition_error, reading_error) if issue is not None)


def format_binding_term(at: WaveRef) -> str:
    match at:
        case ViewWave():
            return 'view'
        case FixedWave(number):
            return str(number)
        case WaveVar(name):
            return name
        case ObservedWave(which):
            return which.value
        case PreviousWave():
            return 'previous'
        case _:
            assert_never(at)


def _listed(waves: list[int]) -> str:
    written = [str(wave) for wave in waves]
    return written[0] if len(written) == 1 else f'{", ".join(written[:-1])} or {written[-1]}'


def _quantifiers(predicate: Predicate) -> Iterator[Exists | Every]:
    for node in _nodes(predicate):
        if isinstance(node, Exists | Every):
            yield node


def _nodes(predicate: Predicate) -> Iterator[Predicate]:
    """Every predicate node, depth first, including those inside member aggregates."""
    yield predicate
    match predicate:
        case And(children) | Or(children):
            for child in children:
                yield from _nodes(child)
        case Not(child) | Exists(_, _, child) | Every(_, _, child):
            yield from _nodes(child)
        case Compare(left, _, right):
            for value in (left, right):
                for where in _member_predicates(value):
                    yield from _nodes(where)
        case InStates() | InRange() | IsMissing() | Moved():
            return
        case _:
            assert_never(predicate)


def _member_predicates(value: Value) -> Iterator[Predicate]:
    match value:
        case Reading() | Number() | Overlap():
            return
        case Arithmetic(_, left, right):
            yield from _member_predicates(left)
            yield from _member_predicates(right)
        case Call(_, arguments):
            for argument in arguments:
                yield from _member_predicates(argument)
        case Members(_, where, of):
            if where is not None:
                yield where
            if of is not None:
                yield from _member_predicates(of)
        case _:
            assert_never(value)


def _readings_in(value: Value) -> Iterator[Reading]:
    match value:
        case Reading():
            yield value
        case Number() | Overlap():
            return
        case Arithmetic(_, left, right):
            yield from _readings_in(left)
            yield from _readings_in(right)
        case Call(_, arguments):
            for argument in arguments:
                yield from _readings_in(argument)
        case Members(_, where, of):
            if where is not None:
                for condition in conditions(where):
                    yield from _condition_readings(condition)
            if of is not None:
                yield from _readings_in(of)
        case _:
            assert_never(value)


def _condition_readings(condition: InStates | InRange | IsMissing | Compare | Moved) -> Iterator[Reading]:
    match condition:
        case InStates(concept, _, at) | InRange(concept, _, _, _, at) | IsMissing(concept, _, at):
            yield Reading(concept, at, of=condition.of)
        case Compare(left, _, right):
            yield from _readings_in(left)
            yield from _readings_in(right)
        case Moved():
            return
        case _:
            assert_never(condition)


def _wave_refs(predicate: Predicate) -> Iterator[WaveRef]:
    for condition in conditions(predicate):
        for reading in _condition_readings(condition):
            yield reading.at
    yield from household_terms(predicate)


def _variables_read(predicate: Predicate) -> Iterator[str]:
    """The wave variables the predicate's readings use (binders don't count)."""
    for at in _wave_refs(predicate):
        if isinstance(at, WaveVar):
            yield at.name


def _concepts_in_order(predicate: Predicate) -> Iterator[str]:
    for condition in conditions(predicate):
        for reading in _condition_readings(condition):
            yield reading.concept
