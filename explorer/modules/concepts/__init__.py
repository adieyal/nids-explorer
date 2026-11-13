"""Concepts: curated, wave-harmonised definitions of survey variables."""

from .application.dtos import ConceptSummary, ValidationReport
from .application.errors import ConceptDefinitionError, ConceptNotFound
from .application.ports import ConceptRepository, ConceptValues, RawVariables, VariableCatalogue
from .domain.automatic import RawVariable
from .domain.model import (
    Binding,
    Concept,
    Entity,
    FrozenMap,
    Kind,
    MissingReason,
    Provenance,
    Source,
    SourceVariable,
    State,
    SurveyModule,
)
from .domain.plan import ConceptValue, DerivedPlan, ValuePlan
from .domain.validation import Issue, Severity
from .domain.weights import Tally, WeightKind, WeightPlan
from .facade import ConceptsFacade

__all__ = [
    'Binding',
    'Concept',
    'ConceptDefinitionError',
    'ConceptNotFound',
    'ConceptRepository',
    'ConceptSummary',
    'ConceptValue',
    'ConceptValues',
    'ConceptsFacade',
    'DerivedPlan',
    'Entity',
    'FrozenMap',
    'Issue',
    'Kind',
    'MissingReason',
    'Provenance',
    'RawVariable',
    'RawVariables',
    'Severity',
    'Source',
    'SourceVariable',
    'State',
    'SurveyModule',
    'Tally',
    'ValidationReport',
    'ValuePlan',
    'VariableCatalogue',
    'WeightKind',
    'WeightPlan',
]
