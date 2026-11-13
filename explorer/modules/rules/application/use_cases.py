from __future__ import annotations

from explorer.modules.concepts import ConceptNotFound, Kind

from ..domain.predicates import WAVES, And, Predicate, readings
from ..domain.validation import ConceptTerms, ValidationReport, validate
from .ports import ConceptLookup, PeopleMatcher


def validate_predicate(concepts: ConceptLookup, predicate: Predicate) -> ValidationReport:
    known: dict[str, ConceptTerms] = {}
    for key in _concept_keys(predicate):
        try:
            known[key] = _terms(concepts, key)
        except ConceptNotFound:
            continue
    return validate(predicate, known, concepts.missing_reasons())


def matching_people(
    concepts: ConceptLookup, people: PeopleMatcher, predicate: Predicate, view_wave: int
) -> tuple[int, ...]:
    if view_wave not in WAVES:
        raise ValueError(f'wave {view_wave} does not exist; waves run {WAVES[0]} to {WAVES[-1]}')
    report = validate_predicate(concepts, predicate)
    if report.errors:
        raise ValueError('; '.join(issue.message for issue in report.errors))
    plans = {(key, wave): concepts.plan(key, wave) for key, wave in readings(predicate, view_wave)}
    return people.matching_people(predicate, view_wave, plans)


def _concept_keys(predicate: Predicate) -> set[str]:
    if isinstance(predicate, And):
        return {key for child in predicate.children for key in _concept_keys(child)}
    return {predicate.concept}


def _terms(concepts: ConceptLookup, key: str) -> ConceptTerms:
    concept = concepts.get_concept(key)
    return ConceptTerms(
        key=concept.key,
        categorical=concept.kind is Kind.CATEGORY,
        states=frozenset(state.key for state in concept.states),
        waves=frozenset(concepts.bound_waves(key)),
    )
