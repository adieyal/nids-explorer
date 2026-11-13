"""The filter syntax used in URLs: `<concept>:<expr>[@<wave>]`, one per filter, a list of filters ANDed.

`<concept>` is a curated key (`marital_status`) or an automatic one (`adult.a_marstt`). State keys are words
(`married`) or, for automatic concepts, source codes (`1`, `-2`).
`<expr>` is `s1,s2` (states), `a..b` (inclusive), `a..<b` (exclusive upper), `..b`, `a..`, `..<b`, `missing`
or `missing(r1,r2)`. Numbers are decimals and may be negative. Formatting a parsed filter returns the same text
whenever its numbers are written canonically (no leading zeros, trailing fractional zeros or `-0`).
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
import re
from typing import assert_never

from .predicates import And, FixedWave, InRange, InStates, IsMissing, ViewWave, WaveRef

KEY = re.compile(r'[a-z][a-z0-9_]*')
CONCEPT = re.compile(r'[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?')
STATE = re.compile(r'[a-z][a-z0-9_]*|0|-?[1-9][0-9]*', re.ASCII)
NUMBER = re.compile(r'-?\d+(\.\d+)?', re.ASCII)
WAVE = re.compile(r'\d+', re.ASCII)


class FilterSyntaxError(ValueError):
    """A filter cannot be parsed; `fragment` is the offending text within `text`."""

    def __init__(self, text: str, fragment: str, reason: str) -> None:
        super().__init__(f'filter {text!r}: {reason}')
        self.text = text
        self.fragment = fragment


def parse_filters(texts: Iterable[str]) -> And | None:
    """Parse URL filters into one AND; `None` when there are no filters."""
    children = tuple(parse_filter(text) for text in texts)
    return And(children) if children else None


def parse_filter(text: str) -> InStates | InRange | IsMissing:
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
    """Write an AND of conditions as URL filters; a nested AND has no filter form and raises `ValueError`."""
    filters: list[str] = []
    for child in predicate.children:
        if isinstance(child, And):
            raise ValueError('a nested AND cannot be written as filters')
        filters.append(format_filter(child))
    return tuple(filters)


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
        case _:
            assert_never(at)
