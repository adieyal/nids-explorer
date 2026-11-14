"""The kinds of search result, their items and the order of the groups (docs/design/phase7.md §1.2–1.3)."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class SearchKind(StrEnum):
    PERSON = 'person'
    HOUSEHOLD = 'household'
    COHORT = 'cohort'
    VIEW = 'view'
    CONCEPT = 'concept'
    VARIABLE = 'variable'


@dataclass(frozen=True)
class PersonItem:
    pid: int
    gender: str | None  # the gender concept's state key
    born: int | None
    waves: tuple[int, ...]


@dataclass(frozen=True)
class HouseholdItem:
    wave: int  # the household's own wave: each wave's household IDs are a disjoint range
    hhid: int
    residents: int | None


@dataclass(frozen=True)
class CohortItem:
    id: str
    name: str
    kind: str  # 'dynamic' or 'snapshot'
    wave: int


@dataclass(frozen=True)
class ViewItem:
    id: str
    name: str
    page: str
    params: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class ConceptItem:
    key: str
    title: str
    kind: str
    entity: str
    waves: tuple[int, ...]


@dataclass(frozen=True)
class VariableItem:
    module: str
    column: str
    label: str
    waves: tuple[int, ...]


type SearchItem = PersonItem | HouseholdItem | CohortItem | ViewItem | ConceptItem | VariableItem


@dataclass(frozen=True)
class Group:
    kind: SearchKind
    more: bool  # the source had more matches than the limit
    items: tuple[SearchItem, ...]


@dataclass(frozen=True)
class SearchResults:
    query: str
    groups: tuple[Group, ...]  # in `group_order`; groups with no items are left out


def is_id_query(query: str) -> bool:
    return query.isascii() and query.isdigit()


def group_order(query: str) -> tuple[SearchKind, ...]:
    """Digits only: people and households. Empty: cohorts and views. Otherwise: cohorts, views, concepts, variables."""
    if is_id_query(query):
        return (SearchKind.PERSON, SearchKind.HOUSEHOLD)
    if not query:
        return (SearchKind.COHORT, SearchKind.VIEW)
    return (SearchKind.COHORT, SearchKind.VIEW, SearchKind.CONCEPT, SearchKind.VARIABLE)
