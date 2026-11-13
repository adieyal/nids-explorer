"""The compact style of the rule language: the filter syntax used in URLs (docs/design/phase4.md §1.2,
docs/design/phase5.md §1.1). One `f=` value is an expression, a list of them ANDed.

An expression combines conditions with `|` (or, loosest), `;` (and) and `!` (not, tightest), grouped by `( )`.
A condition is `<concept>:<expr>[@<wave>]`.

`<concept>` is a curated key (`marital_status`) or an automatic one (`adult.a_marstt`). State keys are words
(`married`) or, for automatic concepts, source codes (`1`, `-2`).
`<expr>` is `s1,s2` (states), `a..b` (inclusive), `a..<b` (exclusive upper), `..b`, `a..`, `..<b`, `missing`
or `missing(r1,r2)`. Numbers are decimals and may be negative. Formatting a parsed filter returns the same text
whenever its numbers are written canonically (no leading zeros, trailing fractional zeros or `-0`).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from decimal import Decimal
import re
from typing import assert_never

from .tree import (
    And,
    Compare,
    Condition,
    Every,
    Exists,
    FixedWave,
    InRange,
    InStates,
    IsMissing,
    Not,
    ObservedWave,
    Or,
    Predicate,
    ViewWave,
    WaveRef,
    WaveVar,
)

KEY = re.compile(r'[a-z][a-z0-9_]*')
CONCEPT = re.compile(r'[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?')
STATE = re.compile(r'[a-z][a-z0-9_]*|0|-?[1-9][0-9]*', re.ASCII)
NUMBER = re.compile(r'-?\d+(\.\d+)?', re.ASCII)
WAVE = re.compile(r'\d+', re.ASCII)
MAX_DEPTH = 16
"""Groups plus `!` nested in one expression."""
OPERATORS = ('|', ';')
STOPS = ('|', ';', '(', ')')


class FilterSyntaxError(ValueError):
    """A filter cannot be parsed; `fragment` is the offending text within `text`."""

    def __init__(self, text: str, fragment: str, reason: str) -> None:
        super().__init__(f'filter {text!r}: {reason}')
        self.text = text
        self.fragment = fragment
        self.reason = reason


def parse_filters(texts: Iterable[str]) -> And | None:
    """Parse URL filters into one AND whose children are never ANDs; `None` when there are no filters."""
    children = tuple(_spliced(And, tuple(parse_expression(text) for text in texts)))
    return And(children) if children else None


def parse_expression(text: str) -> Predicate:
    """Parse one `f=` value, normalised: a one-term group is that term, and an AND in an AND (or an OR in an OR) is
    spliced into it."""
    parser = _Parser(text)
    predicate = parser.expression(0, None)
    if parser.position < len(text):
        raise FilterSyntaxError(text, ')', "')' has no matching '('")
    return predicate


class _Parser:
    """Recursive descent over one `f=` value; `position` is the next unread character."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.position = 0

    def peek(self) -> str:
        return self.text[self.position] if self.position < len(self.text) else ''

    def expression(self, depth: int, group: int | None) -> Predicate:
        """`group` is where the enclosing `(` is, `None` at the top level."""
        children = [self.conjunction(depth, group)]
        while self.peek() == '|':
            self.position += 1
            children.append(self.conjunction(depth, group, after='|'))
        return children[0] if len(children) == 1 else Or(tuple(_spliced(Or, tuple(children))))

    def conjunction(self, depth: int, group: int | None, after: str | None = None) -> Predicate:
        children = [self.term(depth, group, after)]
        while self.peek() == ';':
            self.position += 1
            children.append(self.term(depth, group, ';'))
        return children[0] if len(children) == 1 else And(tuple(_spliced(And, tuple(children))))

    def term(self, depth: int, group: int | None, after: str | None) -> Predicate:
        """`after` is the operator just read, `None` at the start of the text or of a group."""
        start = self.position
        next_character = self.peek()
        if next_character in ('', '|', ';', ')') and (next_character or after is not None or group is not None):
            raise self.missing_term(next_character, group, after)
        if next_character in ('!', '('):
            if depth == MAX_DEPTH:
                raise FilterSyntaxError(
                    self.text, next_character, f'groups and negations nest at most {MAX_DEPTH} deep'
                )
            self.position += 1
            if next_character == '!':
                predicate: Predicate = Not(self.term(depth + 1, group, '!'))
            else:
                predicate = self.expression(depth + 1, start)
                if self.peek() != ')':
                    raise FilterSyntaxError(self.text, self.text[start:], f"{self.text[start:]!r} has no closing ')'")
                self.position += 1
        else:
            predicate = self.condition()
        self.check_term_ends()
        return predicate

    def missing_term(self, next_character: str, group: int | None, after: str | None) -> FilterSyntaxError:
        if after is not None:
            return FilterSyntaxError(self.text, after, f'a condition is missing after {after!r}')
        if next_character in OPERATORS:
            return FilterSyntaxError(self.text, next_character, f'a condition is missing before {next_character!r}')
        if next_character == ')':
            if group is None:
                return FilterSyntaxError(self.text, ')', "')' has no matching '('")
            return FilterSyntaxError(self.text, '()', 'the group is empty')
        assert group is not None
        return FilterSyntaxError(self.text, self.text[group:], f"{self.text[group:]!r} has no closing ')'")

    def condition(self) -> Condition:
        """Scan to the first `|`, `;`, `(` or `)`; a `(` right after `:missing` opens the reason list instead."""
        start = self.position
        while True:
            while self.peek() not in ('', *STOPS):
                self.position += 1
            if self.peek() == '(' and self.text[start : self.position].endswith(':missing'):
                closing = self.text.find(')', self.position)
                self.position = len(self.text) if closing < 0 else closing + 1
                continue
            break
        written = self.text[start : self.position]
        try:
            return parse_filter(written)
        except FilterSyntaxError as error:
            raise FilterSyntaxError(self.text, error.fragment, error.reason) from None

    def check_term_ends(self) -> None:
        """A complete term is followed by an operator, a `)` or the end of the text."""
        next_character = self.peek()
        if next_character == '(':
            raise FilterSyntaxError(self.text, '(', "'(' follows a complete condition")
        if next_character not in ('', '|', ';', ')'):
            end = self.position
            while end < len(self.text) and self.text[end] not in STOPS:
                end += 1
            stray = self.text[self.position : end]
            raise FilterSyntaxError(self.text, stray, f'{stray!r} follows a closed group')


def _spliced(kind: type[And] | type[Or], children: tuple[Predicate, ...]) -> Iterator[Predicate]:
    """`children` with each child of the same kind replaced by its own children."""
    for child in children:
        if isinstance(child, kind):
            yield from child.children
        else:
            yield child


def parse_filter(text: str) -> Condition:
    concept, colon, rest = text.partition(':')
    if not colon:
        raise FilterSyntaxError(text, text, "expected '<concept>:<condition>'")
    if not CONCEPT.fullmatch(concept):
        raise FilterSyntaxError(text, concept, f'{concept!r} is not a concept key')
    expr, at_sign, wave_text = rest.partition('@')
    at: WaveRef = ViewWave()
    if at_sign:
        if not WAVE.fullmatch(wave_text):
            raise FilterSyntaxError(text, wave_text, f'{wave_text!r} is not a wave number')
        at = FixedWave(int(wave_text))
    if not expr:
        raise FilterSyntaxError(text, text, 'the condition is empty')
    if expr == 'missing':
        return IsMissing(concept, (), at)
    if expr.startswith('missing('):
        if not expr.endswith(')'):
            raise FilterSyntaxError(text, expr, f"{expr!r} is missing its closing ')'")
        return IsMissing(concept, _keys(text, expr[len('missing(') : -1], 'missing reason', KEY), at)
    if '..' in expr:
        return _range(text, concept, expr, at)
    return InStates(concept, _keys(text, expr, 'state', STATE), at)


def format_filters(predicate: And) -> tuple[str, ...]:
    """Write an AND as URL filters, one per child, with nested ANDs spliced; an empty AND or OR raises `ValueError`."""
    filters: list[str] = []
    for child in predicate.children:
        if isinstance(child, And):
            filters.extend(format_filters(child))
        else:
            filters.append(format_expression(child))
    return tuple(filters)


def format_expression(predicate: Predicate) -> str:
    """One `f=` value; a compound inside a compound of the other kind, or under `!`, is parenthesised."""
    match predicate:
        case And(children):
            return ';'.join(_operand(child, Or) for child in _nonempty(children, 'an AND'))
        case Or(children):
            return '|'.join(_operand(child, And) for child in _nonempty(children, 'an OR'))
        case Not(child):
            return '!' + _operand(child, And, Or)
        case InStates() | InRange() | IsMissing():
            return format_filter(predicate)
        case Compare() | Exists() | Every():
            raise NotImplementedError('the compact style of temporal rules and comparisons is phase 5 P5-1')
        case _:
            assert_never(predicate)


def _operand(predicate: Predicate, *grouped: type[And] | type[Or]) -> str:
    written = format_expression(predicate)
    return f'({written})' if isinstance(predicate, grouped) else written


def _nonempty(children: tuple[Predicate, ...], what: str) -> tuple[Predicate, ...]:
    if not children:
        raise ValueError(f'{what} needs at least one condition')
    return children


def format_filter(predicate: InStates | InRange | IsMissing) -> str:
    match predicate:
        case InStates(concept, states, at):
            expr = ','.join(states)
        case InRange(concept, minimum, maximum, upper_inclusive, at):
            lower = '' if minimum is None else format_number(minimum)
            upper = '' if maximum is None else ('' if upper_inclusive else '<') + format_number(maximum)
            expr = f'{lower}..{upper}'
        case IsMissing(concept, reasons, at):
            expr = f'missing({",".join(reasons)})' if reasons else 'missing'
        case _:
            assert_never(predicate)
    return f'{concept}:{expr}{_wave_suffix(at)}'


def _keys(text: str, listed: str, what: str, pattern: re.Pattern[str]) -> tuple[str, ...]:
    keys = tuple(listed.split(','))
    for key in keys:
        if not key:
            raise FilterSyntaxError(text, listed, f'the {what} list {listed!r} has an empty entry')
        if not pattern.fullmatch(key):
            raise FilterSyntaxError(text, key, f'{key!r} is not a {what} key')
    return keys


def _range(text: str, concept: str, expr: str, at: WaveRef) -> InRange:
    low, _, high = expr.partition('..')
    upper_inclusive = not high.startswith('<')
    if not upper_inclusive:
        high = high[1:]
        if not high:
            raise FilterSyntaxError(text, expr, f"{expr!r} needs an upper bound after '<'")
    if not low and not high:
        raise FilterSyntaxError(text, expr, f'{expr!r} needs at least one bound')
    return InRange(concept, _bound(text, low), _bound(text, high), upper_inclusive, at)


def _bound(text: str, written: str) -> float | None:
    if not written:
        return None
    if not NUMBER.fullmatch(written):
        raise FilterSyntaxError(text, written, f'{written!r} is not a number')
    return float(written)


def format_number(value: float) -> str:
    if value.is_integer():
        return str(int(value))
    return format(Decimal(repr(value)), 'f')


def _wave_suffix(at: WaveRef) -> str:
    match at:
        case ViewWave():
            return ''
        case FixedWave(number):
            return f'@{number}'
        case WaveVar() | ObservedWave():
            raise NotImplementedError('wave variables and observed waves in atoms are phase 5 P5-1')
        case _:
            assert_never(at)
