from __future__ import annotations

from collections.abc import Iterable, Mapping

from .application.ports import ConceptLookup
from .application.use_cases import validate_predicate
from .domain.evaluation import Truth, Value, evaluate
from .domain.predicates import And, Predicate
from .domain.syntax import format_filters, parse_filters
from .domain.validation import ValidationReport


class RulesFacade:
    def __init__(self, concepts: ConceptLookup) -> None:
        self._concepts = concepts

    @classmethod
    def from_ports(cls, *, concepts: ConceptLookup) -> RulesFacade:
        return cls(concepts)

    def parse_filters(self, texts: Iterable[str]) -> And | None:
        """Raises `FilterSyntaxError` naming the offending text."""
        return parse_filters(texts)

    def format_filters(self, predicate: And) -> tuple[str, ...]:
        return format_filters(predicate)

    def validate(self, predicate: Predicate) -> ValidationReport:
        return validate_predicate(self._concepts, predicate)

    def evaluate(self, predicate: Predicate, view_wave: int, values: Mapping[tuple[str, int], Value]) -> Truth:
        """The reference meaning of `predicate` for one person; SQL compilers are tested against it."""
        return evaluate(predicate, view_wave, values)
