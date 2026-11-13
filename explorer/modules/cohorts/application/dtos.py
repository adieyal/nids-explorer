from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from explorer.modules.rules import Issue, Predicate

from ..domain.kinds import Change, CohortKind
from ..domain.sets import SetOperation


class Status(StrEnum):
    OK = 'ok'
    INVALID = 'invalid'


@dataclass(frozen=True)
class VersionRef:
    """A cohort version as it was when something was made from it; kept after the cohort is renamed or deleted."""

    id: str
    name: str
    version: int


# What crosses the store port. Predicates are JSON documents (None: everyone in the wave), never parsed by the store.


@dataclass(frozen=True)
class StoredVersion:
    """A snapshot's versions hold `predicate` None, which means nothing for a snapshot: its rule lives in the
    origin."""

    version: int
    wave: int
    predicate: str | None
    change: Change
    from_version: int | None
    created: str


@dataclass(frozen=True)
class StoredFromDefinition:
    wave: int
    predicate: str | None
    source: VersionRef | None


@dataclass(frozen=True)
class StoredFromSetOperation:
    operation: SetOperation
    operands: tuple[VersionRef, VersionRef]


type StoredOrigin = StoredFromDefinition | StoredFromSetOperation


@dataclass(frozen=True)
class StoredCohort:
    """`member_count` and `origin` are set for snapshots only."""

    id: str
    name: str
    kind: CohortKind
    version: int
    created: str
    updated: str
    current: StoredVersion
    member_count: int | None
    origin: StoredOrigin | None


@dataclass(frozen=True)
class NewVersion:
    wave: int
    predicate: str | None
    change: Change
    from_version: int | None


@dataclass(frozen=True)
class NewCohort:
    """`members` (ascending, unique) and `origin` are given for snapshots only."""

    name: str
    kind: CohortKind
    first: NewVersion
    members: tuple[int, ...] | None
    origin: StoredOrigin | None


# What the facade returns.


@dataclass(frozen=True)
class Definition:
    """A rule selecting people at `wave`; `predicate` None selects everyone with a record there. `ViewWave`
    conditions read `wave`."""

    wave: int
    predicate: Predicate | None


@dataclass(frozen=True)
class CohortRef:
    id: str
    name: str
    kind: CohortKind
    version: int


@dataclass(frozen=True)
class CohortSummary:
    """`count` is None for dynamic cohorts: listing never queries the survey."""

    ref: CohortRef
    wave: int
    updated: str
    status: Status
    count: int | None


@dataclass(frozen=True)
class FromDefinition:
    """`definition` is None when the stored rule cannot be read; the snapshot's members are unaffected. `wave` is the
    origin's wave, known either way."""

    wave: int
    definition: Definition | None
    source: VersionRef | None


@dataclass(frozen=True)
class FromSetOperation:
    operation: SetOperation
    operands: tuple[VersionRef, VersionRef]


type Origin = FromDefinition | FromSetOperation


@dataclass(frozen=True)
class CohortDetail:
    """`definition` is None for a snapshot (its rule is in `origin`) and for a dynamic cohort whose stored rule cannot
    be read. `count` is None when the cohort is invalid."""

    ref: CohortRef
    wave: int
    created: str
    updated: str
    definition: Definition | None
    status: Status
    issues: tuple[Issue, ...]
    warnings: tuple[Issue, ...]
    count: int | None
    origin: Origin | None


@dataclass(frozen=True)
class VersionEntry:
    """`definition` is None for a snapshot's versions and for a rule that cannot be read; `wave` is always known."""

    version: int
    wave: int
    definition: Definition | None
    change: Change
    from_version: int | None
    created: str


@dataclass(frozen=True)
class ResolvedCohort:
    ref: CohortRef
    wave: int
    members: frozenset[int]
    warnings: tuple[Issue, ...]
