"""Positions in rule text: spans, node paths and the syntax error (docs/design/phase5.md §1.6)."""

from __future__ import annotations

from dataclasses import dataclass

type Path = tuple[int, ...]
"""Child indices from the root: And/Or children `i`; Not child `0`; quantifier body `0`; Compare left `0`, right `1`;
Arithmetic left `0`, right `1`; Call arguments `i`; a members aggregate's `where` or `of` `0`. In a definition, a
recode group or a bin `i`."""


@dataclass(frozen=True)
class Span:
    """Offsets in Unicode code points (Python string indices); `end` is exclusive."""

    start: int
    end: int


class RuleSyntaxError(ValueError):
    """Rule text that cannot be parsed; `text[start:end]` is the offending part."""

    def __init__(self, text: str, start: int, end: int, message: str) -> None:
        super().__init__(f'{text!r}: {message}')
        self.text = text
        self.start = start
        self.end = end
        self.message = message


class FilterSyntaxError(RuleSyntaxError):
    """A URL filter (`f=` value) cannot be parsed; `fragment` is the offending text within `text`."""

    def __init__(self, text: str, start: int, end: int, message: str) -> None:
        super().__init__(text, start, end, message)
        self.args = (f'filter {text!r}: {message}',)
        self.fragment = text[start:end]
        self.reason = message
