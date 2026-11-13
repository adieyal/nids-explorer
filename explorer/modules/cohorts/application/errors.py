from __future__ import annotations

from explorer.modules.rules import Issue

from .dtos import CohortRef


class CohortNotFound(LookupError):
    """No cohort has the id."""

    def __init__(self, cohort_id: str) -> None:
        super().__init__(f'No cohort has the id {cohort_id!r}.')
        self.cohort_id = cohort_id


class CohortInvalid(Exception):
    """The cohort's stored rule cannot be read or no longer validates, so it has no members."""

    def __init__(self, ref: CohortRef, issues: tuple[Issue, ...]) -> None:
        super().__init__(f'The cohort {ref.name!r} has an invalid rule.')
        self.ref = ref
        self.issues = issues


class CohortConflict(Exception):
    """The name is already taken by another cohort, ignoring case."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class StaleVersion(Exception):
    """The edit was made against a version that is no longer current."""

    def __init__(self, cohort_id: str, current: int) -> None:
        super().__init__(f'The cohort {cohort_id!r} has changed; its current version is {current}.')
        self.cohort_id = cohort_id
        self.current = current


class InvalidCohortRequest(ValueError):
    """The request is malformed: a bad name, wave or operand, or a rule with validation errors (`issues`)."""

    def __init__(self, message: str, issues: tuple[Issue, ...] = ()) -> None:
        super().__init__(message)
        self.message = message
        self.issues = issues
