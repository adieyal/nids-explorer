from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Protocol

from explorer.modules.concepts import Concept, ConceptValue, Entity, Tally, ValuePlan, WeightKind, WeightPlan

from ..domain.charts import Reading
from ..domain.coverage import Outcome


@dataclass(frozen=True)
class GroupCounts:
    """How often each usable value occurs in one comparison group, in order of first appearance in the source
    records, and how many records hold no usable value. A derived category has states and no codes, so it counts by
    state key in `states` and leaves `values` empty (docs/design/phase5.md §5.5)."""

    group: str
    values: Mapping[float, int]
    unusable: int
    states: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class StatePeople:
    """Who holds each state of a person concept in one wave, over everyone; `observed` is everyone holding any state."""

    states: Mapping[str, frozenset[int]]
    observed: frozenset[int]


@dataclass(frozen=True)
class Counts:
    groups: tuple[GroupCounts, ...]
    current: ConceptValue | None


@dataclass(frozen=True)
class WeightedTally:
    """The units that carry the weight, by readings, and how many in scope do not."""

    tallies: Mapping[tuple[Reading, ...], Tally]
    uncovered: int


@dataclass(frozen=True)
class WeightedGroup:
    """`GroupCounts` of the units that carry the weight: each value's units and weight sum."""

    group: str
    values: Mapping[float, Tally]
    unusable: Tally
    states: Mapping[str, Tally] = field(default_factory=dict)


@dataclass(frozen=True)
class WeightedCounts:
    """`Counts` of the units that carry the weight; `uncovered` units in scope lack it."""

    groups: tuple[WeightedGroup, ...]
    current: ConceptValue | None
    uncovered: int


class ValueCounts(Protocol):
    def counts(self, plan: ValuePlan, persons: frozenset[int] | None, current: int | None) -> Counts:
        """Value counts per group over the concept relation for `persons` (see `ConceptValues.values`), and the
        value of record `current` (a person or household ID, regardless of `persons`); None if no source holds it."""
        ...

    def outcomes(self, plan: ValuePlan) -> Mapping[Outcome, int]:
        """How many rows of the concept relation for everyone have each `(state, missing_reason)`; `plan` must have a
        source."""
        ...

    def state_people(self, plan: ValuePlan) -> StatePeople:
        """The people of the concept relation for everyone, by state; `plan` must be collected, a category and a
        person plan."""
        ...

    def tally(
        self, plans: tuple[ValuePlan, ...], wave: int, persons: frozenset[int] | None, unit: Entity
    ) -> Mapping[tuple[Reading, ...], int]:
        """How many units hold each combination of readings, one per plan in order, of plans for `wave`.

        The people are those with a `person_wave` record in `wave`, restricted to `persons` unless None. A person unit
        is one of them; a household unit is a distinct household they are linked to in `person_wave` in `wave` (people
        linked to none are not counted), and every plan must then be a household plan. A household plan is read for
        the unit's household. A reading holds the state of a category or the value of a number or money, else its
        missing reason: `NO_RECORD` when the unit has no row in the plan's concept relation, or `NOT_COLLECTED` when
        the plan has no sources.
        """
        ...

    def weighted_tally(
        self, plans: tuple[ValuePlan, ...], wave: int, persons: frozenset[int] | None, unit: Entity, weight: WeightPlan
    ) -> WeightedTally:
        """`tally` with each unit's weight (docs/design/phase7.md §2.4): units and weight sum per combination of
        readings, over the units that carry it, and the number in scope that do not.

        A weight is read from `weight.value` for the unit's household in `weight.wave` (a person unit, only when
        resident if `weight.resident_only`; a household unit) or, for a panel weight, for the person. A unit with no
        row, or a null or non-positive weight, is uncovered.
        """
        ...

    def weighted_counts(
        self, plan: ValuePlan, persons: frozenset[int] | None, current: int | None, weight: WeightPlan
    ) -> WeightedCounts:
        """`counts` of the units that carry the weight, read as `weighted_tally` reads it for the people or households
        of the concept relation; `current` is as in `counts`."""
        ...


class ConceptPlans(Protocol):
    def get_concept(self, key: str) -> Concept:
        """The concept called `key`; raises `ConceptNotFound` if there is none."""
        ...

    def bound_waves(self, key: str) -> tuple[int, ...]:
        """The waves in which the concept is read from a source, ascending."""
        ...

    def plan(self, key: str, wave: int) -> ValuePlan: ...

    def weight_plan(self, kind: WeightKind, wave: int) -> WeightPlan:
        """How the weight of `kind` is read in `wave`; raises `WeightUnavailable` if it has no source there."""
        ...

    def revision(self) -> int:
        """Changes whenever a concept's meaning may change."""
        ...
