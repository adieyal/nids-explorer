from __future__ import annotations

from functools import lru_cache

from explorer.modules.rules import Predicate

from .application.dtos import CohortDetail, CohortSummary, Definition, ResolvedCohort, VersionEntry
from .application.ports import CohortStore, PredicateRules
from .application.use_cases import (
    cohort_versions,
    combine_cohorts,
    create_cohort,
    delete_cohort,
    duplicate_cohort,
    get_cohort,
    list_cohorts,
    resolve_cohort,
    restore_version,
    snapshot_cohort,
    update_cohort,
)
from .domain.kinds import CohortKind
from .domain.sets import SetOperation

MEMBER_CACHE = 16


class CohortsFacade:
    def __init__(self, store: CohortStore, rules: PredicateRules) -> None:
        self._store = store
        self._rules = rules
        # The survey is read-only, so a dynamic cohort version selects the same people until a concept changes; the
        # key takes the concept revision.
        self._cached = lru_cache(maxsize=MEMBER_CACHE)(self._select)

    @classmethod
    def from_ports(cls, *, store: CohortStore, rules: PredicateRules) -> CohortsFacade:
        return cls(store, rules)

    def list(self) -> tuple[CohortSummary, ...]:
        """Every cohort, most recently updated first; never raises for one bad rule and never queries the survey."""
        return list_cohorts(self._store, self._rules)

    def get(self, cohort_id: str) -> CohortDetail:
        """Raises `CohortNotFound`."""
        return get_cohort(self._store, self._rules, self._members, cohort_id)

    def resolve(self, cohort_id: str) -> ResolvedCohort:
        """The cohort's members now. Raises `CohortNotFound`, or `CohortInvalid` for a rule that is unreadable or no
        longer validates."""
        return resolve_cohort(self._store, self._rules, self._members, cohort_id)

    def create(self, name: str, kind: CohortKind, definition: Definition) -> CohortDetail:
        """Raises `InvalidCohortRequest` (with the rule's issues) or `CohortConflict`."""
        self._cached.cache_clear()
        return create_cohort(self._store, self._rules, self._members, name, kind, definition)

    def update(
        self, cohort_id: str, expected_version: int, *, name: str | None = None, definition: Definition | None = None
    ) -> CohortDetail:
        """A name alone adds no version; a changed definition appends an `edited` one. Raises `CohortNotFound`,
        `StaleVersion`, `InvalidCohortRequest` (a snapshot given a predicate, too) or `CohortConflict`."""
        self._cached.cache_clear()
        return update_cohort(self._store, self._rules, self._members, cohort_id, expected_version, name, definition)

    def duplicate(self, cohort_id: str, name: str) -> CohortDetail:
        self._cached.cache_clear()
        return duplicate_cohort(self._store, self._rules, self._members, cohort_id, name)

    def snapshot(self, cohort_id: str, name: str) -> CohortDetail:
        """Raises `CohortInvalid` if the cohort has no members to freeze."""
        self._cached.cache_clear()
        return snapshot_cohort(self._store, self._rules, self._members, cohort_id, name)

    def combine(self, operation: SetOperation, a: str, b: str, name: str) -> CohortDetail:
        """A snapshot at A's wave. Raises `InvalidCohortRequest` if `a == b`, `CohortInvalid` naming a bad operand."""
        self._cached.cache_clear()
        return combine_cohorts(self._store, self._rules, self._members, operation, a, b, name)

    def delete(self, cohort_id: str) -> None:
        """Raises `CohortNotFound`."""
        self._cached.cache_clear()
        delete_cohort(self._store, cohort_id)

    def versions(self, cohort_id: str) -> tuple[VersionEntry, ...]:
        """Newest first. Raises `CohortNotFound`."""
        return cohort_versions(self._store, self._rules, cohort_id)

    def restore(self, cohort_id: str, version: int, expected_version: int) -> CohortDetail:
        """Appends a `restored` version copying `version`. Raises `CohortNotFound`, `StaleVersion` or
        `InvalidCohortRequest`."""
        self._cached.cache_clear()
        return restore_version(self._store, self._rules, self._members, cohort_id, version, expected_version)

    def _members(self, cohort_id: str, version: int, wave: int, predicate: Predicate | None) -> frozenset[int]:
        """Resolved members, cached by cohort, version and concept revision (docs/design/phase5.md §3.4)."""
        return self._cached(cohort_id, version, wave, predicate, self._rules.revision())

    def _select(
        self, cohort_id: str, version: int, wave: int, predicate: Predicate | None, revision: int
    ) -> frozenset[int]:
        del revision  # part of the cache key only
        return frozenset(self._rules.matching_people(predicate, wave))
