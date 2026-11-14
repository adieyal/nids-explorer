from __future__ import annotations

from functools import lru_cache

from .application.dtos import PersonRelatives
from .application.ports import DiagramRenderer, RelativesReader, RosterReader
from .application.use_cases import household_family, household_layout, relatives
from .domain.family import FamilyGraph
from .domain.layout import FamilyLayout

LAYOUT_CACHE = 256


class KinshipFacade:
    def __init__(self, roster: RosterReader, relatives: RelativesReader, renderer: DiagramRenderer) -> None:
        self._roster = roster
        self._relatives = relatives
        self._renderer = renderer
        # The survey is read-only, so cached graphs and layouts never go stale.
        self._by_household = lru_cache(maxsize=LAYOUT_CACHE)(self._household_layout)
        self._by_graph = lru_cache(maxsize=LAYOUT_CACHE)(self._graph_layout)

    @classmethod
    def from_ports(
        cls, *, roster: RosterReader, relatives: RelativesReader, renderer: DiagramRenderer
    ) -> KinshipFacade:
        return cls(roster, relatives, renderer)

    def relatives(self, pid: int) -> PersonRelatives:
        """The person's mother, father and partner in each wave with a record. Raises `PersonNotFound`."""
        return relatives(self._relatives, self._roster, pid)

    def household_family(self, wave: int, hhid: int, residents_only: bool) -> FamilyGraph:
        return household_family(self._roster, wave, hhid, residents_only)

    def household_layout(self, wave: int, hhid: int, residents_only: bool) -> tuple[FamilyGraph, FamilyLayout]:
        """A household's family graph and its geometry, built once per facade for each (wave, hhid, residents)."""
        return self._by_household(wave, hhid, residents_only)

    def _household_layout(self, wave: int, hhid: int, residents_only: bool) -> tuple[FamilyGraph, FamilyLayout]:
        graph = self.household_family(wave, hhid, residents_only)
        return graph, self._by_graph(graph)

    def _graph_layout(self, graph: FamilyGraph) -> FamilyLayout:
        """Equal graphs share one Graphviz run, e.g. a household with no non-residents in both residency views."""
        return household_layout(self._renderer, graph)
