from __future__ import annotations

from itertools import groupby

from ..domain.automatic import RawVariable, automatic_concept, needs_observations, observation_limit, parse_key
from ..domain.model import Concept, Source, SourceVariable
from ..domain.plan import ConceptValue, ValuePlan, value_plan
from ..domain.validation import Severity, validate
from .dtos import ConceptSummary, ValidationReport
from .errors import ConceptNotFound
from .ports import ConceptRepository, ConceptValues, RawVariables, VariableCatalogue


def get_concept(concepts: ConceptRepository, raw: RawVariables, key: str) -> Concept:
    """The curated concept called `key`, else the automatic concept for the column it names."""
    for concept in concepts.all():
        if concept.key == key:
            return concept
    column = parse_key(key)
    variables = tuple(variable for variable in raw.variables() if (variable.module, variable.column) == column)
    if not variables:
        raise ConceptNotFound(key)
    return _automatic(raw, variables)


def bound_waves(concepts: ConceptRepository, raw: RawVariables, key: str) -> tuple[int, ...]:
    return _waves(get_concept(concepts, raw, key))


def get_plan(concepts: ConceptRepository, raw: RawVariables, key: str, wave: int) -> ValuePlan:
    return value_plan(get_concept(concepts, raw, key), wave)


def get_values(
    concepts: ConceptRepository,
    raw: RawVariables,
    values: ConceptValues,
    key: str,
    wave: int,
    persons: frozenset[int] | None,
) -> tuple[ConceptValue, ...]:
    plan = get_plan(concepts, raw, key, wave)
    return values.values(plan, persons) if plan.sources else ()


def search_concepts(
    concepts: ConceptRepository, raw: RawVariables, text: str, limit: int
) -> tuple[ConceptSummary, ...]:
    """Up to `limit` concepts whose key or title, or for an automatic concept any wave's dictionary label, contains
    `text` ignoring case: curated concepts first, in file order, then automatic ones by module and column."""
    wanted = text.casefold()
    found = [_summary(concept) for concept in concepts.all() if wanted in f'{concept.key}\n{concept.title}'.casefold()]
    for _, entries in groupby(raw.variables(), key=lambda variable: (variable.module, variable.column)):
        if len(found) >= limit:
            break
        variables = tuple(entries)
        if any(wanted in f'{variable.key}\n{variable.label}'.casefold() for variable in variables):
            found.append(_summary(_automatic(raw, variables)))
    return tuple(found[:limit])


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


def _automatic(raw: RawVariables, variables: tuple[RawVariable, ...]) -> Concept:
    observed = (
        {
            variable.wave: raw.observed(variable.module, variable.column, variable.wave, observation_limit(variable))
            for variable in variables
        }
        if needs_observations(variables)
        else {}
    )
    return automatic_concept(variables, observed)


def _waves(concept: Concept) -> tuple[int, ...]:
    return tuple(sorted(wave for binding in concept.bindings for wave in binding.waves))


def _summary(concept: Concept) -> ConceptSummary:
    return ConceptSummary(concept.key, concept.title, concept.entity, concept.kind, concept.provenance, _waves(concept))
