from __future__ import annotations

from typing import Protocol

from explorer.modules.concepts import Concept


class ConceptLookup(Protocol):
    def get_concept(self, key: str) -> Concept:
        """The concept called `key`; raises `ConceptNotFound` if there is none."""
        ...

    def bound_waves(self, key: str) -> tuple[int, ...]:
        """The waves in which the concept called `key` is read from a source; raises `ConceptNotFound` if there is
        none."""
        ...

    def missing_reasons(self) -> frozenset[str]:
        """Every reason a concept value can be missing."""
        ...
