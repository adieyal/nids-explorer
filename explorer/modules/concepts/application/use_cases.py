from __future__ import annotations

from ..domain.model import Concept
from ..domain.validation import Severity, validate
from .dtos import ValidationReport
from .errors import ConceptNotFound
from .ports import ConceptRepository, VariableCatalogue


def get_concept(concepts: ConceptRepository, key: str) -> Concept:
    for concept in concepts.all():
        if concept.key == key:
            return concept
    raise ConceptNotFound(key)


def validate_concepts(concepts: ConceptRepository, catalogue: VariableCatalogue) -> ValidationReport:
    defined = concepts.all()
    columns = {
        (source.module, source.column)
        for concept in defined
        for binding in concept.bindings
        for source in binding.sources
    }
    issues = validate(defined, catalogue.variables(columns))
    return ValidationReport(
        tuple(issue for issue in issues if issue.severity is Severity.ERROR),
        tuple(issue for issue in issues if issue.severity is Severity.WARNING),
    )
