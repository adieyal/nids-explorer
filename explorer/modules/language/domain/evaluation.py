"""Reference evaluator: the three-valued meaning of a predicate for one person, which every SQL compiler must match
(docs/adr/0004-predicates-three-valued-logic.md, docs/adr/0013-temporal-rules-semantics-and-compilation.md), and the
value of a derived concept (docs/adr/0014-derived-concepts.md)."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import assert_never

from .definitions import Bins, Definition, Flag, Formula, Recode
from .grounding import assignments
from .tree import (
    WAVES,
    Aggregate,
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
    Observed,
    ObservedWave,
    Operator,
    Or,
    Overlap,
    Predicate,
    PreviousWave,
    Reading,
    Relation,
    Relative,
    Value,
    ViewWave,
    WaveRef,
    WaveVar,
)

OUT_OF_RANGE = 'out_of_range'
UNMAPPED = 'unmapped'
INCOMPLETE = 'incomplete'


class Truth(StrEnum):
    TRUE = 'true'
    FALSE = 'false'
    UNKNOWN = 'unknown'


@dataclass(frozen=True)
class Missing:
    reason: str


type ReadingValue = str | float | Missing
"""An observed state key (category), an observed number (number, money), or a missing value."""

type Values = Mapping[tuple[str, int], ReadingValue]


def evaluate(predicate: Predicate, view_wave: int, values: Values) -> Truth:
    """Evaluate against one person's values keyed by `(concept, wave)`; only `Truth.TRUE` selects the person.

    `values` must hold every reading the evaluation reaches: those `readings(predicate, view_wave)` returns, plus any
    in parts that ground to a constant; a value of the wrong kind raises `TypeError`. Quantifiers enumerate their
    assignments in lexicographic order of their variables."""
    return _Evaluator(view_wave, values, ()).truth(predicate, {})


def derive(definition: Definition, wave: int, values: Values, members: Sequence[Values] = ()) -> ReadingValue:
    """A derived concept's value in `wave` (docs/design/phase5.md §5.3). `values` holds the readings of the definition;
    `members` holds each resident member's readings, for member aggregates."""
    match definition:
        case Formula(expression):
            return _Evaluator(wave, values, members).value(expression, {})
        case Flag(predicate):
            match _Evaluator(wave, values, members).truth(predicate, {}):
                case Truth.TRUE:
                    return 'yes'
                case Truth.FALSE:
                    return 'no'
                case Truth.UNKNOWN:
                    return Missing(INCOMPLETE)
        case Recode(concept, groups, _):
            observed = values[(concept, wave)]
            if isinstance(observed, Missing):
                return observed
            if not isinstance(observed, str):
                raise TypeError(f'{concept} needs a state key, got {observed!r}')
            for group in groups:
                if observed in group.states:
                    return group.key
            return Missing(UNMAPPED)  # listed in `drop`, or (for a definition that no longer checks) unassigned
        case Bins(concept, bins):
            observed = values[(concept, wave)]
            if isinstance(observed, Missing):
                return observed
            if isinstance(observed, str):
                raise TypeError(f'{concept} needs a number, got {observed!r}')
            for item in bins:
                if _within(observed, item.minimum, item.maximum, item.upper_inclusive):
                    return item.key
            return Missing(OUT_OF_RANGE)
        case _:
            assert_never(definition)


def round_half_away(value: float, digits: int) -> float:
    """Round half away from zero, as DuckDB's `round` does."""
    return float(Decimal(repr(value)).quantize(Decimal(1).scaleb(-digits), rounding=ROUND_HALF_UP))


def _within(value: float, minimum: float | None, maximum: float | None, upper_inclusive: bool) -> bool:
    above = minimum is None or value >= minimum
    below = maximum is None or (value <= maximum if upper_inclusive else value < maximum)
    return above and below


def _truth(condition: bool) -> Truth:
    return Truth.TRUE if condition else Truth.FALSE


def _kleene_and(results: list[Truth]) -> Truth:
    if Truth.FALSE in results:
        return Truth.FALSE
    if Truth.UNKNOWN in results:
        return Truth.UNKNOWN
    return Truth.TRUE


def _kleene_or(results: list[Truth]) -> Truth:
    if Truth.TRUE in results:
        return Truth.TRUE
    if Truth.UNKNOWN in results:
        return Truth.UNKNOWN
    return Truth.FALSE


class _Evaluator:
    def __init__(self, view_wave: int, values: Values, members: Sequence[Values]) -> None:
        self.view_wave = view_wave
        self.values = values
        self.members = members

    def truth(self, predicate: Predicate, environment: Mapping[str, int]) -> Truth:
        match predicate:
            case And(children):
                return _kleene_and([self.truth(child, environment) for child in children])
            case Or(children):
                return _kleene_or([self.truth(child, environment) for child in children])
            case Not(child):
                match self.truth(child, environment):
                    case Truth.TRUE:
                        return Truth.FALSE
                    case Truth.FALSE:
                        return Truth.TRUE
                    case Truth.UNKNOWN:
                        return Truth.UNKNOWN
            case InStates(of=Relative()) | InRange(of=Relative()) | IsMissing(of=Relative()):
                raise NotImplementedError('relative conditions are phase 6 (P6-5)')
            case InStates(concept, states, at):
                value = self.read(concept, at, environment)
                if isinstance(value, Missing):
                    return Truth.UNKNOWN
                if not isinstance(value, str):
                    raise TypeError(f'{concept} needs a state key, got {value!r}')
                return _truth(value in states)
            case InRange(concept, minimum, maximum, upper_inclusive, at):
                value = self.read(concept, at, environment)
                if isinstance(value, Missing):
                    return Truth.UNKNOWN
                if isinstance(value, str):
                    raise TypeError(f'{concept} needs a number, got {value!r}')
                return _truth(_within(value, minimum, maximum, upper_inclusive))
            case IsMissing(concept, reasons, at):
                value = self.read(concept, at, environment)
                return _truth(isinstance(value, Missing) and (not reasons or value.reason in reasons))
            case Compare(left, relation, right):
                return self.compare(self.value(left, environment), relation, self.value(right, environment))
            case Moved():
                raise NotImplementedError('moved is phase 6 (P6-5)')
            case Exists(variables, constraints, body):
                return _kleene_or(
                    [
                        self.truth(body, inner)
                        for inner in assignments(variables, constraints, self.view_wave, environment)
                    ]
                )
            case Every(variables, constraints, body):
                return _kleene_and(
                    [
                        self.truth(body, inner)
                        for inner in assignments(variables, constraints, self.view_wave, environment)
                    ]
                )
            case _:
                assert_never(predicate)

    def read(self, concept: str, at: WaveRef, environment: Mapping[str, int]) -> ReadingValue:
        match at:
            case ViewWave():
                return self.values[(concept, self.view_wave)]
            case FixedWave(number):
                return self.values[(concept, number)]
            case WaveVar(name):
                if name not in environment:
                    raise ValueError(f'wave variable {name!r} is not bound by exists or every')
                return self.values[(concept, environment[name])]
            case ObservedWave(which):
                order = list(WAVES) if which is Observed.FIRST else list(reversed(WAVES))
                for wave in order:
                    value = self.values[(concept, wave)]
                    if not isinstance(value, Missing):
                        return value
                return self.values[(concept, order[0])]
            case PreviousWave():
                raise NotImplementedError('previous waves are phase 6 (P6-5)')
            case _:
                assert_never(at)

    def compare(self, left: ReadingValue, relation: Relation, right: ReadingValue) -> Truth:
        if isinstance(left, Missing) or isinstance(right, Missing):
            return Truth.UNKNOWN
        if isinstance(left, str) or isinstance(right, str):
            if not (isinstance(left, str) and isinstance(right, str)):
                raise TypeError(f'cannot compare {left!r} with {right!r}')
            match relation:
                case Relation.EQUAL:
                    return _truth(left == right)
                case Relation.NOT_EQUAL:
                    return _truth(left != right)
                case _:
                    raise TypeError(f'states compare with = and != only, not {relation.value}')
        match relation:
            case Relation.EQUAL:
                return _truth(left == right)
            case Relation.NOT_EQUAL:
                return _truth(left != right)
            case Relation.LESS:
                return _truth(left < right)
            case Relation.AT_MOST:
                return _truth(left <= right)
            case Relation.GREATER:
                return _truth(left > right)
            case Relation.AT_LEAST:
                return _truth(left >= right)
            case _:
                assert_never(relation)

    def value(self, value: Value, environment: Mapping[str, int]) -> ReadingValue:
        """A number, a state key, or the first missing operand, left to right; division by zero is out of range."""
        match value:
            case Reading(of=Relative()):
                raise NotImplementedError('relative readings are phase 6 (P6-5)')
            case Reading(concept, at):
                return self.read(concept, at, environment)
            case Number(number):
                return number
            case Arithmetic(operator, left, right):
                first = self.number(self.value(left, environment))
                if isinstance(first, Missing):
                    return first
                second = self.number(self.value(right, environment))
                if isinstance(second, Missing):
                    return second
                match operator:
                    case Operator.ADD:
                        return first + second
                    case Operator.SUBTRACT:
                        return first - second
                    case Operator.MULTIPLY:
                        return first * second
                    case Operator.DIVIDE:
                        return Missing(OUT_OF_RANGE) if second == 0 else first / second
                    case _:
                        assert_never(operator)
            case Call(function, arguments):
                operands: list[float] = []
                for argument in arguments if function is not Function.ROUND else arguments[:1]:
                    operand = self.number(self.value(argument, environment))
                    if isinstance(operand, Missing):
                        return operand
                    operands.append(operand)
                match function:
                    case Function.MIN:
                        return min(operands)
                    case Function.MAX:
                        return max(operands)
                    case Function.ABS:
                        return abs(operands[0])
                    case Function.ROUND:
                        digits = arguments[1]
                        if not isinstance(digits, Number):
                            raise TypeError('round needs a number of digits')
                        return round_half_away(operands[0], int(digits.value))
                    case _:
                        assert_never(function)
            case Members(aggregate, where, of):
                return self.aggregate(aggregate, where, of)
            case Overlap():
                raise NotImplementedError('resident_overlap is phase 6 (P6-5)')
            case _:
                assert_never(value)

    def number(self, value: ReadingValue) -> float | Missing:
        if isinstance(value, str):
            raise TypeError(f'arithmetic needs a number, got {value!r}')
        return value

    def aggregate(self, aggregate: Aggregate, where: Predicate | None, of: Value | None) -> ReadingValue:
        """Over the household's resident members in the wave; any missing member input is `incomplete`, and so is a
        mean, minimum or maximum over no members."""
        if aggregate is Aggregate.COUNT:
            if where is None:
                return float(len(self.members))
            results = [_Evaluator(self.view_wave, member, ()).truth(where, {}) for member in self.members]
            if Truth.UNKNOWN in results:
                return Missing(INCOMPLETE)
            return float(results.count(Truth.TRUE))
        if of is None:
            raise ValueError(f'{aggregate.value}(members, …) needs a value')
        numbers: list[float] = []
        for member in self.members:
            found = self.number(_Evaluator(self.view_wave, member, ()).value(of, {}))
            if isinstance(found, Missing):
                return Missing(INCOMPLETE)
            numbers.append(found)
        if aggregate is Aggregate.SUM:
            return sum(numbers)
        if not numbers:
            return Missing(INCOMPLETE)
        match aggregate:
            case Aggregate.MEAN:
                return sum(numbers) / len(numbers)
            case Aggregate.MIN:
                return min(numbers)
            case Aggregate.MAX:
                return max(numbers)
            case _:
                raise AssertionError(aggregate)
