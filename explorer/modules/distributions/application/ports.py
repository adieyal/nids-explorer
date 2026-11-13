from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from explorer.modules.concepts import Concept, ConceptValue, ValuePlan

from ..domain.coverage import Outcome


@dataclass(frozen=True)
class GroupCounts:
    """How often each usable value occurs in one comparison group, in order of first appearance in the source
    records, and how many records hold no usable value."""

    group: str
    values: Mapping[float, int]
    unusable: int


@dataclass(frozen=True)
class Counts:
    groups: tuple[GroupCounts, ...]
    current: ConceptValue | None


class ValueCounts(Protocol):
    def counts(self, plan: ValuePlan, persons: frozenset[int] | None, current: int | None) -> Counts:
        """Value counts per group over the concept relation for `persons` (see `ConceptValues.values`), and the
        value of record `current` (a person or household ID, regardless of `persons`); None if no source holds it."""
        ...

    def outcomes(self, plan: ValuePlan) -> Mapping[Outcome, int]:
        """How many rows of the concept relation for everyone have each `(state, missing_reason)`; `plan` must have a
        source."""
        ...


class ConceptPlans(Protocol):
    def get_concept(self, key: str) -> Concept:
        """The concept called `key`; raises `ConceptNotFound` if there is none."""
        ...

    def bound_waves(self, key: str) -> tuple[int, ...]:
        """The waves in which the concept is read from a source, ascending."""
        ...

    def plan(self, key: str, wave: int) -> ValuePlan: ...
