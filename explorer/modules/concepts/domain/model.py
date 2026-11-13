"""Concept vocabulary: a named variable with one meaning across waves, bound per wave to survey sources."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum


class Kind(StrEnum):
    CATEGORY = 'category'
    NUMBER = 'number'
    MONEY = 'money'


class Entity(StrEnum):
    PERSON = 'person'
    HOUSEHOLD = 'household'


class MissingReason(StrEnum):
    NOT_COLLECTED = 'not_collected'
    NO_RECORD = 'no_record'
    MISSING_CODE = 'missing_code'
    OUT_OF_RANGE = 'out_of_range'
    UNMAPPED = 'unmapped'


@dataclass(frozen=True)
class State:
    key: str
    label: str


@dataclass(frozen=True)
class Source:
    """One survey column; values are compared only with others from the same `group`."""

    module: str
    column: str
    group: str


@dataclass(frozen=True)
class Binding:
    """How a concept is read in `waves`: the first source holding a record wins."""

    waves: tuple[int, ...]
    sources: tuple[Source, ...]
    missing: frozenset[int]
    codes: Mapping[int, str]
    dropped: Mapping[int, str]
    minimum: float | None
    maximum: float | None


@dataclass(frozen=True)
class Concept:
    key: str
    title: str
    entity: Entity
    kind: Kind
    unit: str
    note: str
    states: tuple[State, ...]
    bindings: tuple[Binding, ...]


@dataclass(frozen=True)
class SourceVariable:
    """A column as the survey's variable dictionary describes it in one wave."""

    wave: int
    module: str
    column: str
    codes: Mapping[int, str]
