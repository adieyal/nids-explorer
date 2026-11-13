from __future__ import annotations

from dataclasses import dataclass

from ..domain.model import Entity, Kind, Provenance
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
