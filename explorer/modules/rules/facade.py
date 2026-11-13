from __future__ import annotations

from collections.abc import Iterable, Mapping
from functools import lru_cache

from .application.ports import ConceptLookup, PeopleMatcher
from .application.use_cases import matching_people, validate_predicate
from .domain.documents import from_document, to_document
from .domain.evaluation import Truth, Value, evaluate
from .domain.predicates import And, Predicate
from .domain.syntax import format_filters, parse_filters
from .domain.validation import ValidationReport


class RulesFacade:
    def __init__(self, concepts: ConceptLookup, people: PeopleMatcher) -> None:
        self._concepts = concepts
        self._people = people
        # The survey is read-only, so a predicate and view wave always select the same people.
        self._matching = lru_cache(maxsize=32)(self._select)

    @classmethod
    def from_ports(cls, *, concepts: ConceptLookup, people: PeopleMatcher) -> RulesFacade:
        return cls(concepts, people)

    def parse_filters(self, texts: Iterable[str]) -> And | None:
        """Raises `FilterSyntaxError` naming the offending text."""
        return parse_filters(texts)

    def format_filters(self, predicate: And) -> tuple[str, ...]:
        return format_filters(predicate)

    def to_document(self, predicate: Predicate) -> str:
        """The predicate as the JSON document cohorts store."""
        return to_document(predicate)

    def from_document(self, text: str) -> Predicate:
        """Raises `PredicateDocumentError` when `text` is not a predicate document."""
        return from_document(text)

    def validate(self, predicate: Predicate) -> ValidationReport:
        return validate_predicate(self._concepts, predicate)

    def evaluate(self, predicate: Predicate, view_wave: int, values: Mapping[tuple[str, int], Value]) -> Truth:
        """The reference meaning of `predicate` for one person; SQL compilers are tested against it."""
        return evaluate(predicate, view_wave, values)

    def matching_people(self, predicate: Predicate | None, view_wave: int) -> tuple[int, ...]:
        """IDs, ascending, of the people with a record in `view_wave` for whom `predicate` is TRUE; `None` selects
        everyone with a record there.

        Raises `ValueError` when the wave does not exist or the predicate has validation errors.
        """
        return self._matching(predicate, view_wave)

    def _select(self, predicate: Predicate | None, view_wave: int) -> tuple[int, ...]:
        return matching_people(self._concepts, self._people, predicate, view_wave)
