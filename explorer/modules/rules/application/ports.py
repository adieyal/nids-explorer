from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from explorer.modules.concepts import Concept, ValuePlan
from explorer.modules.language import Predicate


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

    def plan(self, key: str, wave: int) -> ValuePlan:
        """How the concept called `key` is read in `wave`; raises `ConceptNotFound` if there is none."""
        ...


class PeopleMatcher(Protocol):
    def matching_people(
        self, predicate: Predicate | None, view_wave: int, plans: Mapping[tuple[str, int], ValuePlan]
    ) -> tuple[int, ...]:
        """IDs, ascending, of the people with a `person_wave` record in `view_wave` for whom `predicate` is TRUE;
        `None` selects all of them.

        Truth is three-valued and must match the reference evaluator (`evaluate`). A condition reads the value of
        `plans[(concept, wave)]`, with the view wave resolved to `view_wave`; a person with no row in the plan's
        concept relation has the value missing for `NO_RECORD`, or `NOT_COLLECTED` when the plan has no sources. A
        household concept is read for the household the person is linked to in `person_wave` in that wave.
        """
        ...
