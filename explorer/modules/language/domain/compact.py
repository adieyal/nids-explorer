"""The compact condition atom of the rule language: phase 4's `f=` condition (docs/design/phase4.md §1.2), extended so
that `@` may name a wave variable, `first` or `last` (docs/design/phase5.md §1.2).

A condition is `<concept>:<expr>[@<wave>]`. `<concept>` is a curated key (`marital_status`) or an automatic one
(`adult.a_marstt`). State keys are words (`married`) or, for automatic concepts, source codes (`1`, `-2`).
`<expr>` is `s1,s2` (states), `a..b` (inclusive), `a..<b` (exclusive upper), `..b`, `a..`, `..<b`, `missing`
or `missing(r1,r2)`. Numbers are decimals and may be negative. `<wave>` is a wave number, a wave variable, `first` or
`last`. Formatting a parsed condition returns the same text whenever its numbers are written canonically (no leading
zeros, trailing fractional zeros or `-0`).
"""

from __future__ import annotations

from decimal import Decimal
import re
from typing import assert_never

from .spans import RuleSyntaxError
from .tree import (
    FixedWave,
    InRange,
    InStates,
    IsMissing,
    Observed,
    ObservedWave,
    PreviousWave,
    Relative,
    ViewWave,
    WaveRef,
    WaveVar,
)

KEY = re.compile(r'[a-z][a-z0-9_]*')
CONCEPT = re.compile(r'[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?')
STATE = re.compile(r'[a-z][a-z0-9_]*|0|-?[1-9][0-9]*', re.ASCII)
NUMBER = re.compile(r'-?\d+(\.\d+)?', re.ASCII)
WAVE = re.compile(r'\d+', re.ASCII)
RESERVED = frozenset(
    'and or not in is missing exists every wave waves any consecutive first last view members where count sum mean '
    'min max abs round recode bins drop define true false mother father partner moved resident_overlap household '
    'previous'.split()
)
"""Never concept keys, wave variables or state keys of curated or user concepts (docs/design/phase5.md §1.2,
docs/design/phase6.md §2.2)."""
RELATIVES = {relative.value: relative for relative in Relative}


def relative_prefix(text: str, start: int, written: str) -> tuple[Relative | None, int]:
    """A `mother.`, `father.` or `partner.` prefix of the key `written` (at `start` in `text`): the relative and the
    length of the prefix, or `(None, 0)`. A relative's relative is a `RuleSyntaxError` (docs/design/phase6.md §2.2)."""
    word, dot, rest = written.partition('.')
    if not dot or word not in RELATIVES:
        return None, 0
    second, second_dot, _ = rest.partition('.')
    if second_dot and second in RELATIVES:
        offset = start + len(word) + 1
        message = f"a relative's relative can't be read; write {word}.{rest[len(second) + 1 :]}"
        raise RuleSyntaxError(text, offset, offset + len(second), message)
    return RELATIVES[word], len(word) + 1


def parse_atom(text: str) -> InStates | InRange | IsMissing:
    """Parse one condition atom; a `RuleSyntaxError` gives offsets within `text`."""
    written, colon, rest = text.partition(':')
    if not colon:
        raise RuleSyntaxError(text, 0, len(text), "expected '<concept>:<condition>'")
    of, prefix = relative_prefix(text, 0, written)
    concept = written[prefix:]
    if not CONCEPT.fullmatch(concept):
        raise RuleSyntaxError(text, prefix, len(written), f'{concept!r} is not a concept key')
    expr, at_sign, wave_text = rest.partition('@')
    expr_start = len(written) + 1
    at: WaveRef = ViewWave()
    if at_sign:
        at = _wave(text, wave_text, expr_start + len(expr) + 1)
    if not expr:
        raise RuleSyntaxError(text, 0, len(text), 'the condition is empty')
    if expr == 'missing':
        return IsMissing(concept, (), at, of=of)
    if expr.startswith('missing('):
        if not expr.endswith(')'):
            raise RuleSyntaxError(text, expr_start, expr_start + len(expr), f"{expr!r} is missing its closing ')'")
        listed_start = expr_start + len('missing(')
        reasons = _keys(text, expr[len('missing(') : -1], listed_start, 'missing reason', KEY)
        return IsMissing(concept, reasons, at, of=of)
    if '..' in expr:
        return _range(text, concept, expr, expr_start, at, of)
    return InStates(concept, _keys(text, expr, expr_start, 'state', STATE), at, of=of)


def _wave(text: str, written: str, start: int) -> WaveRef:
    if WAVE.fullmatch(written):
        return FixedWave(int(written))
    if written == 'previous':
        return PreviousWave()
    for which in Observed:
        if written == which.value:
            return ObservedWave(which)
    if KEY.fullmatch(written) and written not in RESERVED:
        return WaveVar(written)
    raise RuleSyntaxError(text, start, start + len(written), f'{written!r} is not a wave number')


def format_atom(predicate: InStates | InRange | IsMissing) -> str:
    match predicate:
        case InStates(concept, states, at):
            expr = ','.join(states)
        case InRange(concept, minimum, maximum, upper_inclusive, at):
            expr = format_bounds(minimum, maximum, upper_inclusive)
        case IsMissing(concept, reasons, at):
            expr = f'missing({",".join(reasons)})' if reasons else 'missing'
        case _:
            assert_never(predicate)
    return f'{relative_key(concept, predicate.of)}:{expr}{wave_suffix(at)}'


def relative_key(concept: str, of: Relative | None) -> str:
    """The concept key as written, with the relative's prefix: `mother.age`."""
    return concept if of is None else f'{of.value}.{concept}'


def format_bounds(minimum: float | None, maximum: float | None, upper_inclusive: bool) -> str:
    lower = '' if minimum is None else format_number(minimum)
    upper = '' if maximum is None else ('' if upper_inclusive else '<') + format_number(maximum)
    return f'{lower}..{upper}'


def _keys(text: str, listed: str, start: int, what: str, pattern: re.Pattern[str]) -> tuple[str, ...]:
    keys = tuple(listed.split(','))
    offset = start
    for key in keys:
        if not key:
            raise RuleSyntaxError(text, start, start + len(listed), f'the {what} list {listed!r} has an empty entry')
        if not pattern.fullmatch(key):
            raise RuleSyntaxError(text, offset, offset + len(key), f'{key!r} is not a {what} key')
        offset += len(key) + 1
    return keys


def _range(text: str, concept: str, expr: str, start: int, at: WaveRef, of: Relative | None) -> InRange:
    low, _, high = expr.partition('..')
    high_start = start + len(low) + 2
    upper_inclusive = not high.startswith('<')
    if not upper_inclusive:
        high = high[1:]
        high_start += 1
        if not high:
            raise RuleSyntaxError(text, start, start + len(expr), f"{expr!r} needs an upper bound after '<'")
    if not low and not high:
        raise RuleSyntaxError(text, start, start + len(expr), f'{expr!r} needs at least one bound')
    return InRange(concept, _bound(text, low, start), _bound(text, high, high_start), upper_inclusive, at, of=of)


def _bound(text: str, written: str, start: int) -> float | None:
    if not written:
        return None
    if not NUMBER.fullmatch(written):
        raise RuleSyntaxError(text, start, start + len(written), f'{written!r} is not a number')
    return float(written)


def format_number(value: float) -> str:
    if value.is_integer():
        return str(int(value))
    return format(Decimal(repr(value)), 'f')


def wave_suffix(at: WaveRef) -> str:
    """How a wave reference is written after a reading or atom; the view wave is not written."""
    match at:
        case ViewWave():
            return ''
        case FixedWave(number):
            return f'@{number}'
        case WaveVar(name):
            return f'@{name}'
        case ObservedWave(which):
            return f'@{which.value}'
        case PreviousWave():
            return '@previous'
        case _:
            assert_never(at)
