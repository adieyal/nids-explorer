"""Search: federated search and ranking over IDs, variables, curated concepts, cohorts and views; writes nothing
(ADR 0023)."""

from .application.dtos import ColumnEntry, HouseholdEntry, PersonEntry
from .application.ports import CohortList, ConceptList, IdIndex, VariableIndex, ViewList
from .domain.results import (
    CohortItem,
    ConceptItem,
    Group,
    HouseholdItem,
    PersonItem,
    SearchItem,
    SearchKind,
    SearchResults,
    VariableItem,
    ViewItem,
)
from .facade import SearchFacade

__all__ = [
    'CohortItem',
    'CohortList',
    'ColumnEntry',
    'ConceptItem',
    'ConceptList',
    'Group',
    'HouseholdEntry',
    'HouseholdItem',
    'IdIndex',
    'PersonEntry',
    'PersonItem',
    'SearchFacade',
    'SearchItem',
    'SearchKind',
    'SearchResults',
    'VariableIndex',
    'VariableItem',
    'ViewItem',
    'ViewList',
]
