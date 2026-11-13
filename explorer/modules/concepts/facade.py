from __future__ import annotations

from .application.dtos import ValidationReport
from .application.ports import ConceptRepository, VariableCatalogue
from .application.use_cases import get_concept, validate_concepts
from .domain.model import Concept


class ConceptsFacade:
    def __init__(self, concepts: ConceptRepository, catalogue: VariableCatalogue) -> None:
        self._concepts = concepts
        self._catalogue = catalogue

    @classmethod
    def from_ports(cls, *, concepts: ConceptRepository, catalogue: VariableCatalogue) -> ConceptsFacade:
        return cls(concepts, catalogue)

    def list_concepts(self) -> tuple[Concept, ...]:
        return self._concepts.all()

    def get_concept(self, key: str) -> Concept:
        return get_concept(self._concepts, key)

    def validate(self) -> ValidationReport:
        return validate_concepts(self._concepts, self._catalogue)
