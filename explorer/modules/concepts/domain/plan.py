"""Value plans: how one concept is read in one wave, declared for an adapter to execute without deciding anything."""

from __future__ import annotations

from dataclasses import KW_ONLY, dataclass

from explorer.modules.language import WAVES, Definition, Relative

from .model import Concept, Entity, FrozenMap, Kind, MissingReason, Source


@dataclass(frozen=True)
class DerivedPlan:
    """Evaluate `definition` in the plan's wave over `inputs`, the plans of every (concept, wave) it reads; a flag's
    predicate is already ground for this wave. Missing values follow docs/design/phase5.md §5.3."""

    definition: Definition
    inputs: FrozenMap[tuple[str, int], ValuePlan]


@dataclass(frozen=True)
class ValuePlan:
    """Read `concept` in `wave` from `sources`, in priority order.

    For each person or household, the first source holding a record wins. Its raw value is then:
    missing (`MISSING_CODE`) when blank or one of the source's `missing` codes; for a category, the state its source
    code maps to, or `UNMAPPED`; for a number or money, `OUT_OF_RANGE` below `minimum` or above `maximum`.
    No sources means the concept is `NOT_COLLECTED` in the wave; no source holding a record means `NO_RECORD`.
    A derived concept is read through its `derivation` instead of sources, and a relation concept from the household
    graph for its `relation` (docs/design/phase6.md §4.1).
    """

    concept: str
    wave: int
    entity: Entity
    kind: Kind
    sources: tuple[Source, ...]
    minimum: float | None
    maximum: float | None
    _: KW_ONLY
    derivation: DerivedPlan | None = None
    relation: Relative | None = None

    @property
    def collected(self) -> bool:
        return bool(self.sources) or self.derivation is not None or self.relation is not None


DERIVED_GROUP = 'derived'
"""The comparison group of derived concept values, which no survey source holds."""


@dataclass(frozen=True)
class ConceptValue:
    """One row of the concept relation: a person's or household's value of a concept in a wave. `source` is None for a
    derived concept, whose values no survey source holds."""

    id: int
    wave: int
    value: float | None
    state: str | None
    missing_reason: MissingReason | None
    source: Source | None

    @property
    def group(self) -> str:
        return DERIVED_GROUP if self.source is None else self.source.group


def value_plan(concept: Concept, wave: int) -> ValuePlan:
    if concept.relation is not None and wave in WAVES:
        return ValuePlan(concept.key, wave, concept.entity, concept.kind, (), None, None, relation=concept.relation)
    for binding in concept.bindings:
        if wave in binding.waves:
            return ValuePlan(
                concept.key, wave, concept.entity, concept.kind, binding.sources, binding.minimum, binding.maximum
            )
    return ValuePlan(concept.key, wave, concept.entity, concept.kind, (), None, None)
