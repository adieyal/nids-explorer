"""Concept vocabulary: a named variable with one meaning across waves, bound per wave to survey sources."""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import KW_ONLY, dataclass
from enum import StrEnum

from explorer.modules.language import Definition, Relative
from explorer.modules.language import Entity as Entity
from explorer.modules.language import Kind as Kind


class SurveyModule(StrEnum):
    """Survey modules a concept can read; each holds at most one record per person or household and wave."""

    INDIVIDUAL_DERIVED = 'individual_derived'
    ADULT = 'adult'
    CHILD = 'child'
    PROXY = 'proxy'
    LINK = 'link'
    HOUSEHOLD_DERIVED = 'household_derived'
    HOUSEHOLD_QUESTIONNAIRE = 'household_questionnaire'

    @property
    def entity(self) -> Entity:
        household = (SurveyModule.HOUSEHOLD_DERIVED, SurveyModule.HOUSEHOLD_QUESTIONNAIRE)
        return Entity.HOUSEHOLD if self in household else Entity.PERSON


class Provenance(StrEnum):
    """Curated concepts are harmonised by hand; automatic ones read one raw column as the survey labels it; user
    concepts are derived concepts a user defined."""

    CURATED = 'curated'
    AUTOMATIC = 'automatic'
    USER = 'user'


class MissingReason(StrEnum):
    NOT_COLLECTED = 'not_collected'
    NO_RECORD = 'no_record'
    MISSING_CODE = 'missing_code'
    OUT_OF_RANGE = 'out_of_range'
    UNMAPPED = 'unmapped'
    INCOMPLETE = 'incomplete'  # a derived concept's flag is UNKNOWN, or a member's input to an aggregate is missing
    NO_RELATIVE = 'no_relative'  # a relative reading's person has no linked relative (docs/design/phase6.md §2.3)


class FrozenMap[K, V](Mapping[K, V]):
    """An immutable, hashable mapping, so definitions holding code maps are hashable values."""

    __slots__ = ('_items',)

    def __init__(self, items: Mapping[K, V] | Iterable[tuple[K, V]] = ()) -> None:
        self._items: dict[K, V] = dict(items)

    def __getitem__(self, key: K) -> V:
        return self._items[key]

    def __iter__(self) -> Iterator[K]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def __hash__(self) -> int:
        return hash(frozenset(self._items.items()))

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Mapping) and self._items == dict(other.items())

    def __repr__(self) -> str:
        return f'FrozenMap({self._items!r})'


@dataclass(frozen=True)
class State:
    key: str
    label: str


@dataclass(frozen=True)
class Source:
    """One survey column, with its own codes; values are compared only with others from the same `group`.

    `skip_null`: a record whose column is NULL counts as absent, so the next source is tried; only when the next source
    reads the same module (docs/design/phase6.md §4.3)."""

    module: SurveyModule
    column: str
    group: str
    missing: frozenset[int]
    codes: FrozenMap[int, str]
    dropped: FrozenMap[int, str]
    _: KW_ONLY
    skip_null: bool = False


@dataclass(frozen=True)
class Binding:
    """How a concept is read in `waves`: the first source holding a record wins."""

    waves: tuple[int, ...]
    sources: tuple[Source, ...]
    minimum: float | None
    maximum: float | None


@dataclass(frozen=True)
class Concept:
    """`buckets`, for a number or money concept, are the ascending lower edges of the buckets its charts use:
    `(0, 15, 65)` means [0, 15), [15, 65) and [65, ∞). Empty means charts choose their own buckets.

    A derived concept has a `definition` over other concepts and no bindings (docs/adr/0014-derived-concepts.md). A
    relation concept has a `relation` and no bindings; its values come from the household graph (docs/design/phase6.md
    §4.1)."""

    key: str
    title: str
    entity: Entity
    kind: Kind
    unit: str
    note: str
    states: tuple[State, ...]
    bindings: tuple[Binding, ...]
    _: KW_ONLY
    provenance: Provenance = Provenance.CURATED
    buckets: tuple[float, ...] = ()
    definition: Definition | None = None
    relation: Relative | None = None


@dataclass(frozen=True)
class SourceVariable:
    """A column as the survey's variable dictionary describes it in one wave."""

    wave: int
    module: SurveyModule
    column: str
    codes: Mapping[int, str]
