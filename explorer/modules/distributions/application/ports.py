from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Protocol

from explorer.modules.concepts import ConceptValue, ValuePlan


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
