"""Value plans: how one concept is read in one wave, declared for an adapter to execute without deciding anything."""

from __future__ import annotations

from dataclasses import dataclass

from .model import Concept, Entity, Kind, MissingReason, Source


@dataclass(frozen=True)
class ValuePlan:
    """Read `concept` in `wave` from `sources`, in priority order.

    For each person or household, the first source holding a record wins. Its raw value is then:
    missing (`MISSING_CODE`) when blank or one of the source's `missing` codes; for a category, the state its source
    code maps to, or `UNMAPPED`; for a number or money, `OUT_OF_RANGE` below `minimum` or above `maximum`.
    No sources means the concept is `NOT_COLLECTED` in the wave; no source holding a record means `NO_RECORD`.
    """

    concept: str
    wave: int
    entity: Entity
    kind: Kind
    sources: tuple[Source, ...]
    minimum: float | None
    maximum: float | None


@dataclass(frozen=True)
class ConceptValue:
    """One row of the concept relation: a person's or household's value of a concept in a wave."""

    id: int
    wave: int
    value: float | None
    state: str | None
    missing_reason: MissingReason | None
    source: Source

    @property
    def group(self) -> str:
        return self.source.group


def value_plan(concept: Concept, wave: int) -> ValuePlan:
    for binding in concept.bindings:
        if wave in binding.waves:
            return ValuePlan(
                concept.key, wave, concept.entity, concept.kind, binding.sources, binding.minimum, binding.maximum
            )
    return ValuePlan(concept.key, wave, concept.entity, concept.kind, (), None, None)
