from __future__ import annotations

from threading import Lock

from .application.ports import CohortList, ConceptList, IdIndex, VariableIndex, ViewList
from .application.use_cases import Catalogue, Prepared, Sources, load_catalogue, load_variables, search
from .domain.results import SearchKind, SearchResults, VariableItem


class SearchFacade:
    """The variable columns and the curated concepts are fixed while the app runs, so each is loaded once per process,
    on first use. Cohorts and views change in the shared user store, so they are read on every call."""

    def __init__(
        self, ids: IdIndex, variables: VariableIndex, concepts: ConceptList, cohorts: CohortList, views: ViewList
    ) -> None:
        self._ids = ids
        self._variables = variables
        self._concepts = concepts
        self._catalogue: Catalogue | None = None
        self._columns: Prepared[VariableItem] | None = None
        self._lock = Lock()
        self._sources = Sources(ids, self._loaded_catalogue, self._loaded_variables, cohorts, views)

    @classmethod
    def from_ports(
        cls, *, ids: IdIndex, variables: VariableIndex, concepts: ConceptList, cohorts: CohortList, views: ViewList
    ) -> SearchFacade:
        return cls(ids, variables, concepts, cohorts, views)

    def search(self, query: str, kinds: frozenset[SearchKind] | None, limit: int) -> SearchResults:
        """The groups for `query` in `group_order`, restricted to `kinds` (None: all), each with up to `limit` items."""
        return search(self._sources, query, kinds, limit)

    def warm(self) -> None:
        """Loads the fixed sources now."""
        self._loaded_catalogue()
        self._loaded_variables()
        self._ids.warm()

    def _loaded_catalogue(self) -> Catalogue:
        with self._lock:
            if self._catalogue is None:
                self._catalogue = load_catalogue(self._concepts)
            return self._catalogue

    def _loaded_variables(self) -> Prepared[VariableItem]:
        with self._lock:
            if self._columns is None:
                self._columns = load_variables(self._variables)
            return self._columns
