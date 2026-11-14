from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import lru_cache

from explorer.modules.language import (
    And,
    ParsedRule,
    Predicate,
    ReadingKey,
    ReadingValue,
    Truth,
    ValidationReport,
    evaluate,
    format_filters,
    format_readable,
    from_document,
    parse_filters,
    parse_rule,
    to_document,
)

from .application.dtos import RuleCheck
from .application.ports import ConceptLookup, PeopleMatcher
from .application.use_cases import SELECTION_TIMEOUT, check_rule, matching_people, validate_predicate


class RulesFacade:
    def __init__(self, concepts: ConceptLookup, people: PeopleMatcher) -> None:
        self._concepts = concepts
        self._people = people
        # The survey is read-only, so a predicate and view wave select the same people until a concept changes.
        self._cached = lru_cache(maxsize=32)(self._select)

    @classmethod
    def from_ports(cls, *, concepts: ConceptLookup, people: PeopleMatcher) -> RulesFacade:
        return cls(concepts, people)

    def parse_filters(self, texts: Iterable[str]) -> And | None:
        """Raises `FilterSyntaxError` naming the offending text."""
        return parse_filters(texts)

    def format_filters(self, predicate: And) -> tuple[str, ...]:
        return format_filters(predicate)

    def parse_rule(self, text: str) -> ParsedRule:
        """Raises `RuleSyntaxError` with the offending span."""
        return parse_rule(text)

    def format_readable(self, predicate: Predicate) -> str:
        return format_readable(predicate)

    def to_document(self, predicate: Predicate) -> str:
        """The predicate as the JSON document cohorts store."""
        return to_document(predicate)

    def from_document(self, text: str) -> Predicate:
        """Raises `PredicateDocumentError` when `text` is not a predicate document."""
        return from_document(text)

    def validate(self, predicate: Predicate) -> ValidationReport:
        return validate_predicate(self._concepts, predicate)

    def evaluate(self, predicate: Predicate, view_wave: int, values: Mapping[ReadingKey, ReadingValue]) -> Truth:
        """The reference meaning of `predicate` for one person; SQL compilers are tested against it."""
        return evaluate(predicate, view_wave, values)

    def matching_people(self, predicate: Predicate | None, view_wave: int) -> tuple[int, ...]:
        """IDs, ascending, of the people with a record in `view_wave` for whom `predicate` is TRUE; `None` selects
        everyone with a record there.

        Raises `ValueError` when the wave does not exist or the predicate has validation errors, and `RuleTimeout`
        when selecting takes longer than 30 s.
        """
        return self._matching(predicate, view_wave, SELECTION_TIMEOUT)

    def check(self, text: str, view_wave: int, *, count: bool, sql: bool, within: frozenset[int] | None) -> RuleCheck:
        """Errors, warnings, canonical texts and (when asked) the count and SQL of a rule text; never raises for
        mistakes in the text. Raises `ValueError` for a wave that does not exist."""
        return check_rule(
            self._concepts, self._people, self._matching, text, view_wave, count=count, sql=sql, within=within
        )

    def revision(self) -> int:
        """The concept revision; selections cached under an older one are stale."""
        return self._concepts.revision()

    def _matching(self, predicate: Predicate | None, view_wave: int, timeout: float) -> tuple[int, ...]:
        return self._cached(predicate, view_wave, self._concepts.revision(), timeout)

    def _select(self, predicate: Predicate | None, view_wave: int, revision: int, timeout: float) -> tuple[int, ...]:
        del revision  # part of the cache key only
        return matching_people(self._concepts, self._people, predicate, view_wave, timeout)
