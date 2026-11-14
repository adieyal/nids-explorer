from __future__ import annotations

from typing import Protocol

from explorer.modules.rules import Predicate, ValidationReport

from .dtos import NewCohort, NewVersion, StoredCohort, StoredVersion


class PredicateRules(Protocol):
    """Implemented by `RulesFacade`."""

    def validate(self, predicate: Predicate) -> ValidationReport: ...

    def matching_people(self, predicate: Predicate | None, view_wave: int) -> tuple[int, ...]: ...

    def to_document(self, predicate: Predicate) -> str: ...

    def revision(self) -> int:
        """The concept revision; members resolved under an older one are stale."""
        ...

    def from_document(self, text: str) -> Predicate:
        """Raises `PredicateDocumentError` when `text` is not a predicate document."""
        ...


class CohortStore(Protocol):
    """Where cohorts are kept. Ids and timestamps are made by the store."""

    def all(self) -> tuple[StoredCohort, ...]:
        """Every cohort, most recently updated first, then by id."""
        ...

    def get(self, cohort_id: str) -> StoredCohort | None: ...

    def members(self, cohort_id: str) -> tuple[int, ...]:
        """A snapshot's members, ascending; raises `KeyError` if `cohort_id` is not a snapshot."""
        ...

    def add(self, cohort: NewCohort) -> StoredCohort:
        """Raises `CohortConflict` if the name is taken."""
        ...

    def rename(self, cohort_id: str, name: str) -> StoredCohort | None:
        """None if the cohort is gone; raises `CohortConflict` if the name is taken."""
        ...

    def add_version(self, cohort_id: str, expected_version: int, version: NewVersion) -> StoredCohort | None:
        """Appends `version` as the next version and makes it current. None if the cohort is gone; raises
        `StaleVersion` if `expected_version` is not its current version."""
        ...

    def versions(self, cohort_id: str) -> tuple[StoredVersion, ...]:
        """Newest first."""
        ...

    def remove(self, cohort_id: str) -> bool:
        """Deletes the cohort with its versions and members; False if there is none."""
        ...
