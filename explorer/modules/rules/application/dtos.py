from __future__ import annotations

from dataclasses import dataclass

from explorer.modules.language import Predicate, Span


@dataclass(frozen=True)
class Diagnostic:
    """An error or warning about a rule text; `span` is in code points, `None` when it has no place in the text."""

    message: str
    concept: str | None
    span: Span | None


@dataclass(frozen=True)
class RuleCheck:
    """`predicate`, `filters` and `readable` are `None` when there are errors; `count` is the matching people within
    the scope when counting was asked for and finished; `population` is the people with a record in the wave, within
    the scope; `elapsed_ms` is the time spent counting."""

    predicate: Predicate | None
    filters: tuple[str, ...] | None
    readable: str | None
    errors: tuple[Diagnostic, ...]
    warnings: tuple[Diagnostic, ...]
    count: int | None
    population: int | None
    sql: str | None
    elapsed_ms: int | None
