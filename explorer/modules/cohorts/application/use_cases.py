from __future__ import annotations

from collections.abc import Callable

from explorer.modules.rules import Issue, Predicate, PredicateDocumentError

from ..domain.kinds import WAVES, Change, CohortKind
from ..domain.names import InvalidName, cohort_name, same_name
from ..domain.sets import SetOperation, combine
from .dtos import (
    CohortDetail,
    CohortRef,
    CohortSummary,
    Definition,
    FromDefinition,
    FromSetOperation,
    NewCohort,
    NewVersion,
    Origin,
    ResolvedCohort,
    Status,
    StoredCohort,
    StoredFromDefinition,
    StoredFromSetOperation,
    StoredOrigin,
    VersionEntry,
    VersionRef,
)
from .errors import CohortConflict, CohortInvalid, CohortNotFound, InvalidCohortRequest, StaleVersion
from .ports import CohortStore, PredicateRules

type Select = Callable[[str, int, int, Predicate | None], frozenset[int]]
"""The people a dynamic cohort's version selects: (cohort id, version, wave, predicate) -> IDs. The facade caches it
per version, so resolution is one survey query per cohort version."""

UNREADABLE = Issue(None, "This cohort's rule was saved in a format this version cannot read.")


def list_cohorts(store: CohortStore, rules: PredicateRules) -> tuple[CohortSummary, ...]:
    """Validates every cohort without querying the survey; an unreadable or invalid rule is a status, not an error."""
    summaries: list[CohortSummary] = []
    for stored in store.all():
        _, errors, _ = _check(rules, stored)
        summaries.append(
            CohortSummary(_ref(stored), stored.current.wave, stored.updated, _status(errors), stored.member_count)
        )
    return tuple(summaries)


def get_cohort(store: CohortStore, rules: PredicateRules, select: Select, cohort_id: str) -> CohortDetail:
    return _detail(rules, select, _stored(store, cohort_id))


def resolve_cohort(store: CohortStore, rules: PredicateRules, select: Select, cohort_id: str) -> ResolvedCohort:
    """The cohort's members: a snapshot's frozen IDs, or the people its current definition selects now."""
    stored = _stored(store, cohort_id)
    if stored.kind is CohortKind.SNAPSHOT:
        return ResolvedCohort(_ref(stored), stored.current.wave, frozenset(store.members(cohort_id)), ())
    definition, errors, warnings = _check(rules, stored)
    if errors or definition is None:
        raise CohortInvalid(_ref(stored), errors)
    members = select(stored.id, stored.version, definition.wave, definition.predicate)
    return ResolvedCohort(_ref(stored), definition.wave, members, warnings)


def create_cohort(
    store: CohortStore, rules: PredicateRules, select: Select, name: str, kind: CohortKind, definition: Definition
) -> CohortDetail:
    """A snapshot holds the people `definition` selects now; a dynamic cohort re-selects them on every use."""
    checked = _free_name(store, name, None)
    _check_wave(definition.wave)
    document = _document(rules, definition.predicate)
    if kind is CohortKind.DYNAMIC:
        new = NewCohort(checked, kind, NewVersion(definition.wave, document, Change.CREATED, None), None, None)
    else:
        members = tuple(sorted(set(rules.matching_people(definition.predicate, definition.wave))))
        origin = StoredFromDefinition(definition.wave, document, None)
        new = NewCohort(checked, kind, NewVersion(definition.wave, None, Change.CREATED, None), members, origin)
    return _detail(rules, select, store.add(new))


def update_cohort(
    store: CohortStore,
    rules: PredicateRules,
    select: Select,
    cohort_id: str,
    expected_version: int,
    name: str | None,
    definition: Definition | None,
) -> CohortDetail:
    """Renaming adds no version; a changed definition appends an `edited` one. A snapshot may change only its wave."""
    if name is None and definition is None:
        raise InvalidCohortRequest('Give a new name or definition.')
    stored = _stored(store, cohort_id)
    if stored.version != expected_version:
        raise StaleVersion(cohort_id, stored.version)
    checked = _free_name(store, name, cohort_id) if name is not None else None
    if definition is not None:
        _check_wave(definition.wave)
        if stored.kind is CohortKind.SNAPSHOT and definition.predicate is not None:
            raise InvalidCohortRequest("A snapshot's members are fixed; only its wave can change.")
        document = _document(rules, definition.predicate)
        if (definition.wave, document) != (stored.current.wave, stored.current.predicate):
            edited = NewVersion(definition.wave, document, Change.EDITED, None)
            stored = _found(store.add_version(cohort_id, expected_version, edited), cohort_id)
    if checked is not None and checked != stored.name:
        stored = _found(store.rename(cohort_id, checked), cohort_id)
    return _detail(rules, select, stored)


def duplicate_cohort(
    store: CohortStore, rules: PredicateRules, select: Select, cohort_id: str, name: str
) -> CohortDetail:
    """A new cohort of the same kind: a dynamic cohort's current definition, or a snapshot's members and origin."""
    checked = _free_name(store, name, None)
    stored = _stored(store, cohort_id)
    first = NewVersion(stored.current.wave, stored.current.predicate, Change.CREATED, None)
    if stored.kind is CohortKind.DYNAMIC:
        new = NewCohort(checked, stored.kind, first, None, None)
    else:
        new = NewCohort(checked, stored.kind, first, store.members(cohort_id), stored.origin)
    return _detail(rules, select, store.add(new))


def snapshot_cohort(
    store: CohortStore, rules: PredicateRules, select: Select, cohort_id: str, name: str
) -> CohortDetail:
    """A snapshot of the cohort's current members, recording the cohort version they came from."""
    checked = _free_name(store, name, None)
    stored = _stored(store, cohort_id)
    resolved = resolve_cohort(store, rules, select, cohort_id)
    source = VersionRef(stored.id, stored.name, stored.version)
    if stored.kind is CohortKind.DYNAMIC:
        rule = stored.current.predicate
    else:
        # A snapshot's own version holds no rule; its origin's rule, if any, is what selected these members.
        rule = stored.origin.predicate if isinstance(stored.origin, StoredFromDefinition) else None
    origin = StoredFromDefinition(stored.current.wave, rule, source)
    first = NewVersion(stored.current.wave, None, Change.CREATED, None)
    new = NewCohort(checked, CohortKind.SNAPSHOT, first, tuple(sorted(resolved.members)), origin)
    return _detail(rules, select, store.add(new))


def combine_cohorts(
    store: CohortStore,
    rules: PredicateRules,
    select: Select,
    operation: SetOperation,
    a: str,
    b: str,
    name: str,
) -> CohortDetail:
    """A snapshot of the two cohorts' current members combined, at A's wave; `CohortInvalid` names a bad operand."""
    if a == b:
        raise InvalidCohortRequest('Choose two different cohorts.')
    checked = _free_name(store, name, None)
    first, second = (resolve_cohort(store, rules, select, operand) for operand in (a, b))
    members = combine(operation, sorted(first.members), sorted(second.members))
    origin = StoredFromSetOperation(operation, (_version_ref(first.ref), _version_ref(second.ref)))
    version = NewVersion(first.wave, None, Change.CREATED, None)
    return _detail(rules, select, store.add(NewCohort(checked, CohortKind.SNAPSHOT, version, members, origin)))


def delete_cohort(store: CohortStore, cohort_id: str) -> None:
    if not store.remove(cohort_id):
        raise CohortNotFound(cohort_id)


def cohort_versions(store: CohortStore, rules: PredicateRules, cohort_id: str) -> tuple[VersionEntry, ...]:
    """Newest first."""
    stored = _stored(store, cohort_id)
    dynamic = stored.kind is CohortKind.DYNAMIC
    return tuple(
        VersionEntry(
            version.version,
            version.wave,
            _read(rules, version.wave, version.predicate) if dynamic else None,
            version.change,
            version.from_version,
            version.created,
        )
        for version in store.versions(cohort_id)
    )


def restore_version(
    store: CohortStore, rules: PredicateRules, select: Select, cohort_id: str, version: int, expected_version: int
) -> CohortDetail:
    """Appends a `restored` version copying `version`, which must still read and validate."""
    stored = _stored(store, cohort_id)
    target = next((entry for entry in store.versions(cohort_id) if entry.version == version), None)
    if target is None:
        raise InvalidCohortRequest(f'The cohort has no version {version}.')
    if stored.kind is CohortKind.DYNAMIC and target.predicate is not None:
        definition = _read(rules, target.wave, target.predicate)
        if definition is None:
            raise InvalidCohortRequest(f'Version {version} cannot be read.', (UNREADABLE,))
        _document(rules, definition.predicate)
    restored = NewVersion(target.wave, target.predicate, Change.RESTORED, version)
    return _detail(rules, select, _found(store.add_version(cohort_id, expected_version, restored), cohort_id))


def _detail(rules: PredicateRules, select: Select, stored: StoredCohort) -> CohortDetail:
    definition, errors, warnings = _check(rules, stored)
    if stored.kind is CohortKind.SNAPSHOT:
        count = stored.member_count
    elif errors or definition is None:
        count = None
    else:
        count = len(select(stored.id, stored.version, definition.wave, definition.predicate))
    return CohortDetail(
        _ref(stored),
        stored.current.wave,
        stored.created,
        stored.updated,
        definition,
        _status(errors),
        errors,
        warnings,
        count,
        _origin(rules, stored.origin),
    )


def _check(
    rules: PredicateRules, stored: StoredCohort
) -> tuple[Definition | None, tuple[Issue, ...], tuple[Issue, ...]]:
    """A dynamic cohort's definition with its validation errors and warnings. Snapshots are never invalid and have
    no definition of their own."""
    if stored.kind is CohortKind.SNAPSHOT:
        return None, (), ()
    definition = _read(rules, stored.current.wave, stored.current.predicate)
    if definition is None:
        return None, (UNREADABLE,), ()
    if definition.predicate is None:
        return definition, (), ()
    report = rules.validate(definition.predicate)
    return definition, report.errors, report.warnings


def _read(rules: PredicateRules, wave: int, document: str | None) -> Definition | None:
    """The stored rule as a definition; None if the document cannot be read."""
    if document is None:
        return Definition(wave, None)
    try:
        return Definition(wave, rules.from_document(document))
    except PredicateDocumentError:
        return None


def _document(rules: PredicateRules, predicate: Predicate | None) -> str | None:
    """`predicate` as the document to store; `InvalidCohortRequest` if it has validation errors."""
    if predicate is None:
        return None
    report = rules.validate(predicate)
    if report.errors:
        raise InvalidCohortRequest('The rule has errors.', report.errors)
    return rules.to_document(predicate)


def _origin(rules: PredicateRules, origin: StoredOrigin | None) -> Origin | None:
    match origin:
        case None:
            return None
        case StoredFromDefinition(wave, predicate, source):
            return FromDefinition(wave, _read(rules, wave, predicate), source)
        case StoredFromSetOperation(operation, operands):
            return FromSetOperation(operation, operands)


def _free_name(store: CohortStore, name: str, cohort_id: str | None) -> str:
    """`name` trimmed and checked to be free for cohort `cohort_id` (None for a new cohort)."""
    try:
        checked = cohort_name(name)
    except InvalidName as error:
        raise InvalidCohortRequest(str(error)) from None
    if any(same_name(checked, other.name) for other in store.all() if other.id != cohort_id):
        raise CohortConflict(f'A cohort called {checked!r} already exists. Choose a different name.')
    return checked


def _check_wave(wave: int) -> None:
    if wave not in WAVES:
        raise InvalidCohortRequest('Choose a wave from 1 to 4.')


def _stored(store: CohortStore, cohort_id: str) -> StoredCohort:
    return _found(store.get(cohort_id), cohort_id)


def _found(stored: StoredCohort | None, cohort_id: str) -> StoredCohort:
    if stored is None:
        raise CohortNotFound(cohort_id)
    return stored


def _ref(stored: StoredCohort) -> CohortRef:
    return CohortRef(stored.id, stored.name, stored.kind, stored.version)


def _version_ref(ref: CohortRef) -> VersionRef:
    return VersionRef(ref.id, ref.name, ref.version)


def _status(errors: tuple[Issue, ...]) -> Status:
    return Status.INVALID if errors else Status.OK
