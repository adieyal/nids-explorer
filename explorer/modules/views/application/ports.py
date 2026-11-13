from __future__ import annotations

from typing import Protocol

from explorer.modules.concepts import Concept

from ..domain.params import Param, ViewPage
from .dtos import StoredView


class ConceptLookup(Protocol):
    """Implemented by `ConceptsFacade`."""

    def get_concept(self, key: str) -> Concept:
        """Raises `ConceptNotFound` if no concept is called `key`."""
        ...


class ViewStore(Protocol):
    """Where views are kept. Ids and timestamps are made by the store; a taken name raises `ViewConflict`."""

    def all(self, page: ViewPage | None) -> tuple[StoredView, ...]:
        """The views of `page` (None: every page), most recently updated first, then by id."""
        ...

    def get(self, view_id: str) -> StoredView | None: ...

    def add(self, name: str, page: ViewPage, params: tuple[Param, ...]) -> StoredView: ...

    def replace(self, view_id: str, name: str, params: tuple[Param, ...]) -> StoredView | None:
        """None if there is no view with `view_id`."""
        ...

    def remove(self, view_id: str) -> bool:
        """False if there is no view with `view_id`."""
        ...
