from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from explorer.modules.language import Definition, Span

from ..domain.model import Entity, Kind, Provenance, State
from ..domain.validation import Issue


@dataclass(frozen=True)
class ValidationReport:
    errors: tuple[Issue, ...]
    warnings: tuple[Issue, ...]


@dataclass(frozen=True)
class ConceptSummary:
    """A concept as a search result lists it; `waves` are the waves it is read in."""

    key: str
    title: str
    entity: Entity
    kind: Kind
    provenance: Provenance
    waves: tuple[int, ...]


class Status(StrEnum):
    OK = 'ok'
    INVALID = 'invalid'


@dataclass(frozen=True)
class Diagnostic:
    """An error or warning about a definition text; `span` is in code points, `None` when it has no place in the
    text."""

    message: str
    concept: str | None
    span: Span | None


@dataclass(frozen=True)
class DefinitionCheck:
    """What a definition text yields (docs/design/phase5.md §5.2). `definition` and `readable` are `None` when it does
    not parse; `kind`, `unit` and `entity` are `None`, `waves` empty and `states` `None` when there are errors.
    `states` is set for a category only; `unit` is the inferred one."""

    definition: Definition | None
    readable: str | None
    errors: tuple[Diagnostic, ...]
    warnings: tuple[Diagnostic, ...]
    kind: Kind | None
    unit: str | None
    entity: Entity | None
    waves: tuple[int, ...]
    states: tuple[State, ...] | None


@dataclass(frozen=True)
class UserConceptSummary:
    """A user concept as the list of them shows it. An invalid one has `kind`, `entity` `None`, empty `waves`, and
    `unit` is only its stored override; `issues` say why. `definition` is the readable text (`None` if the stored
    document cannot be read); `issues` spans refer to it."""

    key: str
    title: str
    kind: Kind | None
    unit: str | None
    entity: Entity | None
    waves: tuple[int, ...]
    status: Status
    issues: tuple[Diagnostic, ...]
    updated: str
    definition: str | None
    note: str


# What crosses the store port. Definitions are JSON documents (§5.4), never parsed by the store.


@dataclass(frozen=True)
class NewConcept:
    """`unit` None means the inferred unit."""

    key: str
    title: str
    unit: str | None
    note: str
    definition: str


@dataclass(frozen=True)
class StoredConcept:
    key: str
    title: str
    unit: str | None
    note: str
    definition: str
    created: str
    updated: str
