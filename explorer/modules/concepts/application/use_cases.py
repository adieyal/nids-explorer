from __future__ import annotations

from ..domain.model import Concept, Source, SourceVariable
from ..domain.plan import ConceptValue, ValuePlan, value_plan
from ..domain.validation import Severity, validate
from .dtos import ValidationReport
from .errors import ConceptNotFound
from .ports import ConceptRepository, ConceptValues, VariableCatalogue


def get_concept(concepts: ConceptRepository, key: str) -> Concept:
    for concept in concepts.all():
        if concept.key == key:
            return concept
    raise ConceptNotFound(key)


def bound_waves(concepts: ConceptRepository, key: str) -> tuple[int, ...]:
    return tuple(sorted(wave for binding in get_concept(concepts, key).bindings for wave in binding.waves))


def get_plan(concepts: ConceptRepository, key: str, wave: int) -> ValuePlan:
    return value_plan(get_concept(concepts, key), wave)


def get_values(
    concepts: ConceptRepository, values: ConceptValues, key: str, wave: int, persons: frozenset[int] | None
) -> tuple[ConceptValue, ...]:
    plan = get_plan(concepts, key, wave)
    return values.values(plan, persons) if plan.sources else ()


def get_source_variable(catalogue: VariableCatalogue, wave: int, source: Source) -> SourceVariable | None:
    entries = catalogue.variables({(source.module, source.column)})
    return next((entry for entry in entries if entry.wave == wave), None)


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
