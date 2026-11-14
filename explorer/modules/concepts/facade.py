from __future__ import annotations

from .application.dtos import ConceptSummary, ValidationReport
from .application.ports import ConceptRepository, ConceptValues, RawVariables, VariableCatalogue
from .application.use_cases import (
    bound_waves,
    get_concept,
    get_plan,
    get_source_variable,
    get_values,
    search_concepts,
    validate_concepts,
)
from .domain.model import Concept, MissingReason, Source, SourceVariable
from .domain.plan import ConceptValue, ValuePlan


class ConceptsFacade:
    def __init__(
        self, concepts: ConceptRepository, catalogue: VariableCatalogue, values: ConceptValues, raw: RawVariables
    ) -> None:
        self._concepts = concepts
        self._catalogue = catalogue
        self._values = values
        self._raw = raw

    @classmethod
    def from_ports(
        cls, *, concepts: ConceptRepository, catalogue: VariableCatalogue, values: ConceptValues, raw: RawVariables
    ) -> ConceptsFacade:
        return cls(concepts, catalogue, values, raw)

    def list_concepts(self) -> tuple[Concept, ...]:
        """The curated concepts; automatic ones are only generated on request."""
        return self._concepts.all()

    def get_concept(self, key: str) -> Concept:
        """The curated concept called `key`, else the automatic concept for the `<module>.<column>` it names; raises
        `ConceptNotFound` if there is neither."""
        return get_concept(self._concepts, self._raw, key)

    def search(self, text: str, limit: int) -> tuple[ConceptSummary, ...]:
        """Up to `limit` concepts matching `text` by key, title or dictionary label, curated ones first."""
        return search_concepts(self._concepts, self._raw, text, limit)

    def bound_waves(self, key: str) -> tuple[int, ...]:
        """The waves in which the concept is read from a source, ascending; every other wave does not collect it."""
        return bound_waves(self._concepts, self._raw, key)

    def missing_reasons(self) -> frozenset[MissingReason]:
        """Every reason a concept value can be missing."""
        return frozenset(MissingReason)

    def revision(self) -> int:
        """Changes whenever a concept's meaning may change; constant until user concepts exist (phase 5 P5-5b)."""
        return 0

    def plan(self, key: str, wave: int) -> ValuePlan:
        """How the concept is read in `wave`; a plan without sources means the wave does not collect it."""
        return get_plan(self._concepts, self._raw, key, wave)

    def values(self, key: str, wave: int, persons: frozenset[int] | None = None) -> tuple[ConceptValue, ...]:
        """The concept relation in `wave`, for everyone or for `persons` (see `ConceptValues.values`)."""
        return get_values(self._concepts, self._raw, self._values, key, wave, persons)

    def source_variable(self, wave: int, source: Source) -> SourceVariable | None:
        """The dictionary entry, with code labels, for a source in `wave`."""
        return get_source_variable(self._catalogue, wave, source)

    def validate(self) -> ValidationReport:
        return validate_concepts(self._concepts, self._catalogue)
