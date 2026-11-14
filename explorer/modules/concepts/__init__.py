"""Concepts: curated, wave-harmonised definitions of survey variables."""

from .application.dtos import (
    ConceptSummary,
    DefinitionCheck,
    Diagnostic,
    NewConcept,
    Status,
    StoredConcept,
    UserConceptSummary,
    ValidationReport,
)
from .application.errors import (
    ConceptConflict,
    ConceptDefinitionError,
    ConceptInUse,
    ConceptInvalid,
    ConceptNotFound,
    InvalidConceptRequest,
    WeightUnavailable,
)
from .application.ports import ConceptRepository, ConceptValues, RawVariables, UserConceptStore, VariableCatalogue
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
from .domain.plan import DERIVED_GROUP, ConceptValue, DerivedPlan, ValuePlan
from .domain.validation import Issue, Severity
from .domain.weights import WEIGHT_CONCEPTS, Tally, WeightKind, WeightPlan
from .facade import ConceptsFacade

__all__ = [
    'DERIVED_GROUP',
    'WEIGHT_CONCEPTS',
    'Binding',
    'Concept',
    'ConceptConflict',
    'ConceptDefinitionError',
    'ConceptInUse',
    'ConceptInvalid',
    'ConceptNotFound',
    'ConceptRepository',
    'ConceptSummary',
    'ConceptValue',
    'ConceptValues',
    'ConceptsFacade',
    'DefinitionCheck',
    'DerivedPlan',
    'Diagnostic',
    'Entity',
    'FrozenMap',
    'InvalidConceptRequest',
    'Issue',
    'Kind',
    'MissingReason',
    'NewConcept',
    'Provenance',
    'RawVariable',
    'RawVariables',
    'Severity',
    'Source',
    'SourceVariable',
    'State',
    'Status',
    'StoredConcept',
    'SurveyModule',
    'Tally',
    'UserConceptStore',
    'UserConceptSummary',
    'ValidationReport',
    'ValuePlan',
    'VariableCatalogue',
    'WeightKind',
    'WeightPlan',
    'WeightUnavailable',
]
