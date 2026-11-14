from __future__ import annotations

from collections.abc import Collection
from typing import Protocol

from ..domain.automatic import RawVariable
from ..domain.model import Concept, SourceVariable, SurveyModule
from ..domain.plan import ConceptValue, ValuePlan
from .dtos import NewConcept, StoredConcept


class ConceptRepository(Protocol):
    def all(self) -> tuple[Concept, ...]: ...


class UserConceptStore(Protocol):
    """Where user concepts are kept (docs/design/phase5.md §5.6). Timestamps are made by the store; every write bumps
    the revision."""

    def all(self) -> tuple[StoredConcept, ...]:
        """Every user concept, in key order."""
        ...

    def get(self, key: str) -> StoredConcept | None: ...

    def add(self, concept: NewConcept) -> StoredConcept:
        """Raises `ConceptConflict` if the key is taken."""
        ...

    def replace(self, key: str, concept: NewConcept) -> StoredConcept | None:
        """None if there is no concept called `key`."""
        ...

    def remove(self, key: str) -> bool:
        """False if there is no concept called `key`."""
        ...

    def revision(self) -> int:
        """A number that changes on every write."""
        ...


class VariableCatalogue(Protocol):
    def variables(self, columns: Collection[tuple[SurveyModule, str]]) -> tuple[SourceVariable, ...]:
        """Every wave's dictionary entry for each `(module, column)` requested."""
        ...


class ConceptValues(Protocol):
    def values(self, plan: ValuePlan, persons: frozenset[int] | None) -> tuple[ConceptValue, ...]:
        """The concept relation: a row for every person or household with a record in any of the plan's sources.

        `persons` restricts it to those people, or, for a household concept, to their households in the plan's wave
        (as linked in `person_wave`). None means everyone.
        """
        ...


class RawVariables(Protocol):
    def variables(self) -> tuple[RawVariable, ...]:
        """Every wave's dictionary entry for every column a concept can read (one its module's table holds as numbers),
        ordered by module, column and wave."""
        ...

    def observed(self, module: SurveyModule, column: str, wave: int, limit: int) -> tuple[float, ...]:
        """Up to `limit` distinct non-blank values of the column among the module's records in `wave`, largest first."""
        ...
