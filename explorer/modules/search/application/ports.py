from __future__ import annotations

from typing import Protocol

from explorer.modules.cohorts import CohortSummary
from explorer.modules.concepts import Concept
from explorer.modules.views import View, ViewPage

from .dtos import ColumnEntry, HouseholdEntry, PersonEntry


class IdIndex(Protocol):
    def people(self, prefix: str, limit: int) -> tuple[PersonEntry, ...]:
        """Up to `limit` people whose pid starts with `prefix`, ascending pid."""
        ...

    def households(self, prefix: str, limit: int) -> tuple[HouseholdEntry, ...]:
        """Up to `limit` household snapshots whose hhid starts with `prefix`, ascending hhid (IDs are unique across
        waves)."""
        ...

    def warm(self) -> None:
        """Loads now whatever the index keeps in memory, so the first search after a start is not the slow one."""
        ...


class VariableIndex(Protocol):
    def columns(self) -> tuple[ColumnEntry, ...]:
        """One entry per (module, column) in variable_dictionary: the latest wave's label and the waves it occurs in."""
        ...


class ConceptList(Protocol):  # satisfied by ConceptsFacade
    def list_concepts(self) -> tuple[Concept, ...]: ...

    def bound_waves(self, key: str) -> tuple[int, ...]: ...


class CohortList(Protocol):  # satisfied by CohortsFacade
    def list(self) -> tuple[CohortSummary, ...]: ...


class ViewList(Protocol):  # satisfied by ViewsFacade
    def list(self, page: ViewPage | None) -> tuple[View, ...]: ...
