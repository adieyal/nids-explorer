from __future__ import annotations

from explorer.modules.concepts import Concept, ConceptNotFound, Kind

from ..domain.predicates import And, Predicate
from ..domain.validation import ConceptTerms, ValidationReport, validate
from .ports import ConceptLookup


def validate_predicate(concepts: ConceptLookup, predicate: Predicate) -> ValidationReport:
    known: dict[str, ConceptTerms] = {}
    for key in _concept_keys(predicate):
        try:
            known[key] = _terms(concepts.get_concept(key))
        except ConceptNotFound:
            continue
    return validate(predicate, known, concepts.missing_reasons())


def _concept_keys(predicate: Predicate) -> set[str]:
    if isinstance(predicate, And):
        return {key for child in predicate.children for key in _concept_keys(child)}
    return {predicate.concept}


def _terms(concept: Concept) -> ConceptTerms:
    return ConceptTerms(
        key=concept.key,
        categorical=concept.kind is Kind.CATEGORY,
        states=frozenset(state.key for state in concept.states),
        waves=frozenset(wave for binding in concept.bindings for wave in binding.waves),
    )
