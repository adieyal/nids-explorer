from __future__ import annotations

from .application.dtos import ValidationReport
from .application.ports import ConceptRepository, ConceptValues, VariableCatalogue
from .application.use_cases import (
    bound_waves,
    get_concept,
    get_plan,
    get_source_variable,
    get_values,
    validate_concepts,
)
from .domain.model import Concept, MissingReason, Source, SourceVariable
from .domain.plan import ConceptValue, ValuePlan


class ConceptsFacade:
    def __init__(self, concepts: ConceptRepository, catalogue: VariableCatalogue, values: ConceptValues) -> None:
        self._concepts = concepts
        self._catalogue = catalogue
        self._values = values

    @classmethod
    def from_ports(
        cls, *, concepts: ConceptRepository, catalogue: VariableCatalogue, values: ConceptValues
    ) -> ConceptsFacade:
        return cls(concepts, catalogue, values)

    def list_concepts(self) -> tuple[Concept, ...]:
        return self._concepts.all()

    def get_concept(self, key: str) -> Concept:
        return get_concept(self._concepts, key)

    def bound_waves(self, key: str) -> tuple[int, ...]:
        """The waves in which the concept is read from a source, ascending; every other wave does not collect it."""
        return bound_waves(self._concepts, key)

    def missing_reasons(self) -> frozenset[MissingReason]:
        """Every reason a concept value can be missing."""
        return frozenset(MissingReason)

    def plan(self, key: str, wave: int) -> ValuePlan:
        """How the concept is read in `wave`; a plan without sources means the wave does not collect it."""
        return get_plan(self._concepts, key, wave)

    def values(self, key: str, wave: int, persons: frozenset[int] | None = None) -> tuple[ConceptValue, ...]:
        """The concept relation in `wave`, for everyone or for `persons` (see `ConceptValues.values`)."""
        return get_values(self._concepts, self._values, key, wave, persons)

    def source_variable(self, wave: int, source: Source) -> SourceVariable | None:
        """The dictionary entry, with code labels, for a source in `wave`."""
        return get_source_variable(self._catalogue, wave, source)

    def validate(self) -> ValidationReport:
        return validate_concepts(self._concepts, self._catalogue)
