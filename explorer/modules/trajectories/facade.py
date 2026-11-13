from __future__ import annotations

from .application.ports import ConceptPlans, TrajectoryReader


class TrajectoriesFacade:
    """Contract stub: PR A replaces this file with the facade of docs/design/phase3.md §2.6. Only `from_ports` is fixed
    here; the methods need domain types that PR A adds."""

    def __init__(self, reader: TrajectoryReader, concepts: ConceptPlans) -> None:
        self._reader = reader
        self._concepts = concepts

    @classmethod
    def from_ports(cls, *, reader: TrajectoryReader, concepts: ConceptPlans) -> TrajectoriesFacade:
        return cls(reader, concepts)
