from __future__ import annotations

from collections.abc import Collection
from typing import Protocol

from ..domain.model import Concept, SourceVariable


class ConceptRepository(Protocol):
    def all(self) -> tuple[Concept, ...]: ...


class VariableCatalogue(Protocol):
    def variables(self, columns: Collection[tuple[str, str]]) -> tuple[SourceVariable, ...]:
        """Every wave's dictionary entry for each `(module, column)` requested."""
        ...
