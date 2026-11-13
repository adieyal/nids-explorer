from __future__ import annotations

from .application.dtos import View
from .application.ports import ConceptLookup, ViewStore
from .application.use_cases import create_view, delete_view, get_view, list_views, update_view
from .domain.params import Param, ViewPage


class ViewsFacade:
    def __init__(self, store: ViewStore, concepts: ConceptLookup) -> None:
        self._store = store
        self._concepts = concepts

    @classmethod
    def from_ports(cls, *, store: ViewStore, concepts: ConceptLookup) -> ViewsFacade:
        return cls(store, concepts)

    def list(self, page: ViewPage | None) -> tuple[View, ...]:
        """The views of `page` (None: every page), most recently updated first, each with its current issues."""
        return list_views(self._store, self._concepts, page)

    def get(self, view_id: str) -> View:
        """Raises `ViewNotFound`."""
        return get_view(self._store, self._concepts, view_id)

    def create(self, name: str, page: ViewPage, params: tuple[Param, ...]) -> View:
        """Raises `InvalidView` (with issues) or `ViewConflict`."""
        return create_view(self._store, self._concepts, name, page, params)

    def update(self, view_id: str, *, name: str | None = None, params: tuple[Param, ...] | None = None) -> View:
        """Renames the view and/or replaces its parameters. Raises `ViewNotFound`, `InvalidView` or `ViewConflict`."""
        return update_view(self._store, self._concepts, view_id, name, params)

    def delete(self, view_id: str) -> None:
        """Raises `ViewNotFound`."""
        delete_view(self._store, view_id)
