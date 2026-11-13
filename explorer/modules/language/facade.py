from __future__ import annotations

from collections.abc import Iterable

from .domain.documents import from_document, to_document
from .domain.formatting import format_filters, format_readable
from .domain.parser import ParsedRule, parse_filters, parse_rule
from .domain.tree import And, Predicate


class LanguageFacade:
    """The rule language is pure, so it needs no ports; callers normally use the root's functions directly."""

    @classmethod
    def from_ports(cls) -> LanguageFacade:
        return cls()

    def parse_filters(self, texts: Iterable[str]) -> And | None:
        return parse_filters(texts)

    def format_filters(self, predicate: And) -> tuple[str, ...]:
        return format_filters(predicate)

    def parse_rule(self, text: str) -> ParsedRule:
        return parse_rule(text)

    def format_readable(self, predicate: Predicate) -> str:
        return format_readable(predicate)

    def to_document(self, predicate: Predicate) -> str:
        return to_document(predicate)

    def from_document(self, text: str) -> Predicate:
        return from_document(text)
