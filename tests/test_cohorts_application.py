"""Cohorts use cases through the facade, over a fake store and fake rules."""

from collections.abc import Mapping
from dataclasses import replace
import unittest

from explorer.modules.cohorts import (
    Change,
    CohortConflict,
    CohortInvalid,
    CohortKind,
    CohortNotFound,
    CohortRef,
    CohortsFacade,
    Definition,
    FromDefinition,
    FromSetOperation,
    InvalidCohortRequest,
    NewCohort,
    NewVersion,
    SetOperation,
    StaleVersion,
    Status,
    StoredCohort,
    StoredFromDefinition,
    StoredVersion,
    VersionRef,
)
from explorer.modules.language import from_document, to_document
from explorer.modules.rules import (
    And,
    InRange,
    InStates,
    Issue,
    Not,
    Or,
    Predicate,
    PredicateDocumentError,
    ValidationReport,
    ViewWave,
)

GIRLS = InStates('gender', ('female',), ViewWave())
TEENS = InRange('age', 13, 19, True, ViewWave())
BROKEN = InStates('retired_concept', ('x',), ViewWave())
UNREADABLE = '{"kind":"quantifier"}'


class FakeRules:
    """Selects fixed people per (predicate, wave); concepts named in `unknown` fail validation."""

    def __init__(self, selected: Mapping[tuple[Predicate | None, int], tuple[int, ...]]) -> None:
        self.selected = dict(selected)
        self.unknown = {'retired_concept'}
        self.calls = 0
        self.concepts_revision = 0

    def validate(self, predicate: Predicate) -> ValidationReport:
        errors = tuple(
            Issue(key, f'No concept is called {key!r}.') for key in _concepts(predicate) if key in self.unknown
        )
        warnings = tuple(Issue(key, 'Read at the view wave.') for key in _concepts(predicate) if key == 'age')
        return ValidationReport(errors, warnings)

    def matching_people(self, predicate: Predicate | None, view_wave: int) -> tuple[int, ...]:
        self.calls += 1
        return self.selected.get((predicate, view_wave), ())

    def revision(self) -> int:
        return self.concepts_revision

    def to_document(self, predicate: Predicate) -> str:
        return to_document(predicate)

    def from_document(self, text: str) -> Predicate:
        return from_document(text)


def _concepts(predicate: Predicate) -> list[str]:
    match predicate:
        case And(children) | Or(children):
            return [key for child in children for key in _concepts(child)]
        case Not(child):
            return _concepts(child)
        case _:
            return [predicate.concept]


class FakeStore:
    """An in-memory `CohortStore` with the adapter's semantics."""

    def __init__(self) -> None:
        self.cohorts: dict[str, StoredCohort] = {}
        self.history: dict[str, list[StoredVersion]] = {}
        self.snapshots: dict[str, tuple[int, ...]] = {}
        self.ticks = 0

    def all(self) -> tuple[StoredCohort, ...]:
        by_id = sorted(self.cohorts.values(), key=lambda cohort: cohort.id)
        return tuple(sorted(by_id, key=lambda cohort: cohort.updated, reverse=True))

    def get(self, cohort_id: str) -> StoredCohort | None:
        return self.cohorts.get(cohort_id)

    def members(self, cohort_id: str) -> tuple[int, ...]:
        return self.snapshots[cohort_id]

    def add(self, cohort: NewCohort) -> StoredCohort:
        self._free(cohort.name, None)
        self.ticks += 1
        cohort_id, now = f'c{self.ticks}', self._now()
        first = StoredVersion(1, cohort.first.wave, cohort.first.predicate, cohort.first.change, None, now)
        member_count = len(cohort.members) if cohort.members is not None else None
        stored = StoredCohort(cohort_id, cohort.name, cohort.kind, 1, now, now, first, member_count, cohort.origin)
        self.cohorts[cohort_id], self.history[cohort_id] = stored, [first]
        if cohort.members is not None:
            self.snapshots[cohort_id] = cohort.members
        return stored

    def rename(self, cohort_id: str, name: str) -> StoredCohort | None:
        if cohort_id not in self.cohorts:
            return None
        self._free(name, cohort_id)
        self.cohorts[cohort_id] = replace(self.cohorts[cohort_id], name=name, updated=self._now())
        return self.cohorts[cohort_id]

    def add_version(self, cohort_id: str, expected_version: int, version: NewVersion) -> StoredCohort | None:
        stored = self.cohorts.get(cohort_id)
        if stored is None:
            return None
        if stored.version != expected_version:
            raise StaleVersion(cohort_id, stored.version)
        now = self._now()
        entry = StoredVersion(
            expected_version + 1, version.wave, version.predicate, version.change, version.from_version, now
        )
        self.history[cohort_id].append(entry)
        self.cohorts[cohort_id] = replace(stored, version=entry.version, updated=now, current=entry)
        return self.cohorts[cohort_id]

    def versions(self, cohort_id: str) -> tuple[StoredVersion, ...]:
        return tuple(reversed(self.history.get(cohort_id, [])))

    def remove(self, cohort_id: str) -> bool:
        self.history.pop(cohort_id, None)
        self.snapshots.pop(cohort_id, None)
        return self.cohorts.pop(cohort_id, None) is not None

    def _free(self, name: str, cohort_id: str | None) -> None:
        if any(other.name.casefold() == name.casefold() for other in self.cohorts.values() if other.id != cohort_id):
            raise CohortConflict('taken')

    def _now(self) -> str:
        self.ticks += 1
        return f'2026-11-13T10:00:{self.ticks:02d}+00:00'


class CohortsTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.store = FakeStore()
        self.rules = FakeRules(
            {
                (GIRLS, 2): (5, 3, 1),
                (GIRLS, 3): (1, 7),
                (And((GIRLS, TEENS)), 2): (3,),
                (None, 2): (1, 2, 3, 4, 5),
                (TEENS, 2): (3, 4),
            }
        )
        self.cohorts = CohortsFacade.from_ports(store=self.store, rules=self.rules)

    def put_dynamic(self, name: str, document: str | None, wave: int = 2) -> str:
        """A dynamic cohort written straight to the store, bypassing validation on write."""
        return self.store.add(
            NewCohort(name, CohortKind.DYNAMIC, NewVersion(wave, document, Change.CREATED, None), None, None)
        ).id


class CreateTests(CohortsTestCase):
    def test_dynamic(self) -> None:
        detail = self.cohorts.create(' Girls ', CohortKind.DYNAMIC, Definition(2, GIRLS))
        self.assertEqual(detail.ref, CohortRef(detail.ref.id, 'Girls', CohortKind.DYNAMIC, 1))
        self.assertEqual((detail.wave, detail.definition, detail.status), (2, Definition(2, GIRLS), Status.OK))
        self.assertEqual((detail.count, detail.origin, detail.issues), (3, None, ()))
        stored = self.store.cohorts[detail.ref.id]
        self.assertEqual(stored.current.predicate, to_document(GIRLS))
        self.assertEqual(stored.current.change, Change.CREATED)
        self.assertIsNone(stored.member_count)

    def test_dynamic_everyone_in_a_wave(self) -> None:
        detail = self.cohorts.create('Everyone', CohortKind.DYNAMIC, Definition(2, None))
        self.assertEqual((detail.definition, detail.count), (Definition(2, None), 5))
        self.assertIsNone(self.store.cohorts[detail.ref.id].current.predicate)

    def test_snapshot_freezes_the_people_selected_now(self) -> None:
        detail = self.cohorts.create('Girls now', CohortKind.SNAPSHOT, Definition(2, GIRLS))
        self.assertEqual((detail.ref.kind, detail.count, detail.definition), (CohortKind.SNAPSHOT, 3, None))
        self.assertEqual(detail.origin, FromDefinition(2, Definition(2, GIRLS), None))
        self.assertEqual(self.store.snapshots[detail.ref.id], (1, 3, 5))
        self.assertIsNone(self.store.cohorts[detail.ref.id].current.predicate)
        self.assertEqual(self.store.cohorts[detail.ref.id].origin, StoredFromDefinition(2, to_document(GIRLS), None))

    def test_rejects_validation_errors_bad_waves_and_names(self) -> None:
        with self.assertRaises(InvalidCohortRequest) as caught:
            self.cohorts.create('Bad', CohortKind.DYNAMIC, Definition(2, And((GIRLS, BROKEN))))
        self.assertEqual(
            caught.exception.issues, (Issue('retired_concept', "No concept is called 'retired_concept'."),)
        )
        for wave in (0, 5):
            with self.subTest(wave=wave), self.assertRaises(InvalidCohortRequest):
                self.cohorts.create('Bad', CohortKind.DYNAMIC, Definition(wave, GIRLS))
        for name in ('  ', 'x' * 81):
            with self.subTest(name=name), self.assertRaises(InvalidCohortRequest):
                self.cohorts.create(name, CohortKind.DYNAMIC, Definition(2, GIRLS))
        self.assertEqual(self.store.cohorts, {})

    def test_names_are_unique_ignoring_case(self) -> None:
        self.cohorts.create('Girls', CohortKind.DYNAMIC, Definition(2, GIRLS))
        with self.assertRaises(CohortConflict):
            self.cohorts.create(' GIRLS', CohortKind.SNAPSHOT, Definition(2, GIRLS))

    def test_warnings_pass_through(self) -> None:
        detail = self.cohorts.create('Teens', CohortKind.DYNAMIC, Definition(2, TEENS))
        self.assertEqual((detail.status, detail.warnings), (Status.OK, (Issue('age', 'Read at the view wave.'),)))


class UpdateTests(CohortsTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.id = self.cohorts.create('Girls', CohortKind.DYNAMIC, Definition(2, GIRLS)).ref.id

    def test_a_name_alone_adds_no_version(self) -> None:
        detail = self.cohorts.update(self.id, 1, name='  Young women ')
        self.assertEqual((detail.ref.name, detail.ref.version), ('Young women', 1))
        self.assertEqual(len(self.cohorts.versions(self.id)), 1)

    def test_a_changed_definition_appends_an_edited_version(self) -> None:
        detail = self.cohorts.update(self.id, 1, definition=Definition(2, And((GIRLS, TEENS))))
        self.assertEqual((detail.ref.version, detail.count), (2, 1))
        self.assertEqual([entry.change for entry in self.cohorts.versions(self.id)], [Change.EDITED, Change.CREATED])
        detail = self.cohorts.update(self.id, 2, definition=Definition(3, And((GIRLS, TEENS))))
        self.assertEqual((detail.ref.version, detail.wave), (3, 3))

    def test_an_unchanged_definition_adds_no_version(self) -> None:
        detail = self.cohorts.update(self.id, 1, name='Women', definition=Definition(2, GIRLS))
        self.assertEqual((detail.ref.name, detail.ref.version), ('Women', 1))

    def test_a_stale_version_is_refused(self) -> None:
        self.cohorts.update(self.id, 1, definition=Definition(3, GIRLS))
        with self.assertRaises(StaleVersion) as caught:
            self.cohorts.update(self.id, 1, definition=Definition(2, TEENS))
        self.assertEqual(caught.exception.current, 2)
        with self.assertRaises(StaleVersion):
            self.cohorts.update(self.id, 1, name='Other')
        self.assertEqual(self.store.cohorts[self.id].name, 'Girls')

    def test_errors(self) -> None:
        with self.assertRaises(InvalidCohortRequest):
            self.cohorts.update(self.id, 1)
        with self.assertRaises(InvalidCohortRequest):
            self.cohorts.update(self.id, 1, definition=Definition(2, BROKEN))
        with self.assertRaises(CohortNotFound):
            self.cohorts.update('missing', 1, name='x')
        self.cohorts.create('Taken', CohortKind.DYNAMIC, Definition(2, None))
        with self.assertRaises(CohortConflict):
            self.cohorts.update(self.id, 1, name='taken', definition=Definition(3, GIRLS))
        self.assertEqual(self.store.cohorts[self.id].version, 1)

    def test_a_snapshot_may_change_only_its_wave(self) -> None:
        snapshot = self.cohorts.create('Frozen', CohortKind.SNAPSHOT, Definition(2, GIRLS)).ref.id
        with self.assertRaises(InvalidCohortRequest) as caught:
            self.cohorts.update(snapshot, 1, definition=Definition(2, TEENS))
        self.assertEqual(caught.exception.message, "A snapshot's members are fixed; only its wave can change.")
        detail = self.cohorts.update(snapshot, 1, definition=Definition(3, None))
        self.assertEqual((detail.wave, detail.ref.version, detail.count), (3, 2, 3))
        self.assertEqual(self.store.snapshots[snapshot], (1, 3, 5))


class DerivedCohortTests(CohortsTestCase):
    def test_duplicate_keeps_the_kind(self) -> None:
        dynamic = self.cohorts.create('Girls', CohortKind.DYNAMIC, Definition(2, GIRLS)).ref.id
        copy = self.cohorts.duplicate(dynamic, 'Girls 2')
        self.assertEqual(
            (copy.ref.kind, copy.definition, copy.ref.version), (CohortKind.DYNAMIC, Definition(2, GIRLS), 1)
        )
        snapshot = self.cohorts.create('Frozen', CohortKind.SNAPSHOT, Definition(2, GIRLS)).ref.id
        copy = self.cohorts.duplicate(snapshot, 'Frozen 2')
        self.assertEqual(copy.origin, FromDefinition(2, Definition(2, GIRLS), None))
        self.assertEqual(self.store.snapshots[copy.ref.id], (1, 3, 5))
        with self.assertRaises(CohortConflict):
            self.cohorts.duplicate(snapshot, 'frozen')

    def test_snapshot_of_a_dynamic_cohort_records_its_source(self) -> None:
        dynamic = self.cohorts.create('Girls', CohortKind.DYNAMIC, Definition(2, GIRLS)).ref.id
        self.cohorts.update(dynamic, 1, definition=Definition(3, GIRLS))
        detail = self.cohorts.snapshot(dynamic, 'Girls in wave 3')
        self.assertEqual((detail.ref.kind, detail.wave, detail.count), (CohortKind.SNAPSHOT, 3, 2))
        self.assertEqual(detail.origin, FromDefinition(3, Definition(3, GIRLS), VersionRef(dynamic, 'Girls', 2)))

    def test_snapshot_of_a_snapshot_keeps_the_rule_that_selected_it(self) -> None:
        first = self.cohorts.create('Frozen', CohortKind.SNAPSHOT, Definition(2, GIRLS)).ref.id
        detail = self.cohorts.snapshot(first, 'Frozen again')
        self.assertEqual(detail.origin, FromDefinition(2, Definition(2, GIRLS), VersionRef(first, 'Frozen', 1)))
        self.assertEqual(self.store.snapshots[detail.ref.id], (1, 3, 5))

    def test_snapshot_of_an_invalid_cohort_is_refused(self) -> None:
        broken = self.put_dynamic('Broken', UNREADABLE)
        with self.assertRaises(CohortInvalid):
            self.cohorts.snapshot(broken, 'Frozen')

    def test_combine(self) -> None:
        girls = self.cohorts.create('Girls', CohortKind.DYNAMIC, Definition(3, GIRLS)).ref.id
        teens = self.cohorts.create('Teens', CohortKind.SNAPSHOT, Definition(2, TEENS)).ref.id
        expected = {SetOperation.UNION: 4, SetOperation.INTERSECTION: 0, SetOperation.DIFFERENCE: 2}
        for operation, count in expected.items():
            with self.subTest(operation=operation):
                detail = self.cohorts.combine(operation, girls, teens, f'Girls {operation} teens')
                self.assertEqual((detail.ref.kind, detail.wave, detail.count), (CohortKind.SNAPSHOT, 3, count))
                operands = (VersionRef(girls, 'Girls', 1), VersionRef(teens, 'Teens', 1))
                self.assertEqual(detail.origin, FromSetOperation(operation, operands))
        union = self.cohorts.list()[2].ref.id
        self.assertEqual(self.store.snapshots[union], (1, 3, 4, 7))

    def test_combine_errors(self) -> None:
        girls = self.cohorts.create('Girls', CohortKind.DYNAMIC, Definition(2, GIRLS)).ref.id
        with self.assertRaises(InvalidCohortRequest):
            self.cohorts.combine(SetOperation.UNION, girls, girls, 'Twice')
        broken = self.put_dynamic('Broken', to_document(BROKEN))
        with self.assertRaises(CohortInvalid) as caught:
            self.cohorts.combine(SetOperation.UNION, girls, broken, 'Both')
        self.assertEqual(caught.exception.ref.id, broken)
        with self.assertRaises(CohortNotFound):
            self.cohorts.combine(SetOperation.UNION, girls, 'missing', 'Both')


class VersionTests(CohortsTestCase):
    def test_restore_appends_a_restored_version(self) -> None:
        cohort = self.cohorts.create('Girls', CohortKind.DYNAMIC, Definition(2, GIRLS)).ref.id
        self.cohorts.update(cohort, 1, definition=Definition(2, TEENS))
        detail = self.cohorts.restore(cohort, 1, 2)
        self.assertEqual((detail.ref.version, detail.definition), (3, Definition(2, GIRLS)))
        newest = self.cohorts.versions(cohort)[0]
        self.assertEqual((newest.version, newest.change, newest.from_version), (3, Change.RESTORED, 1))
        self.assertEqual([entry.version for entry in self.cohorts.versions(cohort)], [3, 2, 1])
        with self.assertRaises(StaleVersion):
            self.cohorts.restore(cohort, 2, 2)
        with self.assertRaises(InvalidCohortRequest):
            self.cohorts.restore(cohort, 9, 3)

    def test_restore_fixes_an_invalid_cohort(self) -> None:
        cohort = self.cohorts.create('Girls', CohortKind.DYNAMIC, Definition(2, GIRLS)).ref.id
        self.store.add_version(cohort, 1, NewVersion(2, UNREADABLE, Change.EDITED, None))
        self.assertEqual(self.cohorts.get(cohort).status, Status.INVALID)
        self.assertIsNone(self.cohorts.versions(cohort)[0].definition)
        self.assertEqual(self.cohorts.versions(cohort)[0].wave, 2)
        with self.assertRaises(InvalidCohortRequest):
            self.cohorts.restore(cohort, 2, 2)
        self.assertEqual(self.cohorts.restore(cohort, 1, 2).status, Status.OK)

    def test_snapshot_versions_have_no_definition(self) -> None:
        snapshot = self.cohorts.create('Frozen', CohortKind.SNAPSHOT, Definition(2, GIRLS)).ref.id
        (entry,) = self.cohorts.versions(snapshot)
        self.assertEqual((entry.wave, entry.definition, entry.change), (2, None, Change.CREATED))


class InvalidTests(CohortsTestCase):
    def test_an_unreadable_document_is_a_status(self) -> None:
        cohort = self.put_dynamic('Future', UNREADABLE)
        detail = self.cohorts.get(cohort)
        self.assertEqual((detail.status, detail.count, detail.definition), (Status.INVALID, None, None))
        self.assertEqual(
            detail.issues, (Issue(None, "This cohort's rule was saved in a format this version cannot read."),)
        )
        with self.assertRaises(CohortInvalid) as caught:
            self.cohorts.resolve(cohort)
        self.assertEqual(caught.exception.issues, detail.issues)

    def test_validation_errors_are_a_status(self) -> None:
        cohort = self.put_dynamic('Retired', to_document(And((GIRLS, BROKEN))))
        detail = self.cohorts.get(cohort)
        self.assertEqual((detail.status, detail.count), (Status.INVALID, None))
        self.assertEqual(detail.definition, Definition(2, And((GIRLS, BROKEN))))
        self.assertEqual([issue.concept for issue in detail.issues], ['retired_concept'])

    def test_list_never_raises_for_one_bad_row(self) -> None:
        self.cohorts.create('Girls', CohortKind.DYNAMIC, Definition(2, GIRLS))
        self.put_dynamic('Future', UNREADABLE)
        self.put_dynamic('Retired', to_document(BROKEN))
        self.cohorts.create('Frozen', CohortKind.SNAPSHOT, Definition(2, GIRLS))
        calls = self.rules.calls
        listed = {summary.ref.name: (summary.status, summary.count) for summary in self.cohorts.list()}
        self.assertEqual(
            listed,
            {
                'Girls': (Status.OK, None),
                'Future': (Status.INVALID, None),
                'Retired': (Status.INVALID, None),
                'Frozen': (Status.OK, 3),
            },
        )
        self.assertEqual(self.rules.calls, calls)
        self.assertEqual(
            [summary.ref.name for summary in self.cohorts.list()], ['Frozen', 'Retired', 'Future', 'Girls']
        )

    def test_update_with_a_valid_definition_fixes_the_cohort(self) -> None:
        cohort = self.put_dynamic('Future', UNREADABLE)
        detail = self.cohorts.update(cohort, 1, definition=Definition(2, GIRLS))
        self.assertEqual((detail.status, detail.count, detail.ref.version), (Status.OK, 3, 2))

    def test_snapshots_are_never_invalid(self) -> None:
        self.rules.unknown.add('gender')
        origin = StoredFromDefinition(2, UNREADABLE, None)
        stored = self.store.add(
            NewCohort('Old', CohortKind.SNAPSHOT, NewVersion(2, None, Change.IMPORTED, None), (4, 9), origin)
        )
        detail = self.cohorts.get(stored.id)
        self.assertEqual((detail.status, detail.count), (Status.OK, 2))
        self.assertEqual(detail.origin, FromDefinition(2, None, None))
        self.assertEqual(self.cohorts.resolve(stored.id).members, frozenset({4, 9}))


class ResolveTests(CohortsTestCase):
    def test_resolve(self) -> None:
        dynamic = self.cohorts.create('Teens', CohortKind.DYNAMIC, Definition(2, TEENS))
        resolved = self.cohorts.resolve(dynamic.ref.id)
        self.assertEqual((resolved.ref, resolved.wave, resolved.members), (dynamic.ref, 2, frozenset({3, 4})))
        self.assertEqual(resolved.warnings, (Issue('age', 'Read at the view wave.'),))
        with self.assertRaises(CohortNotFound):
            self.cohorts.resolve('missing')

    def test_members_are_cached_by_version_and_cleared_on_write(self) -> None:
        cohort = self.cohorts.create('Girls', CohortKind.DYNAMIC, Definition(2, GIRLS)).ref.id
        calls = self.rules.calls
        for _ in range(3):
            self.cohorts.resolve(cohort)
            self.cohorts.get(cohort)
        self.assertEqual(self.rules.calls, calls)
        self.cohorts.update(cohort, 1, definition=Definition(3, GIRLS))
        self.assertEqual(self.cohorts.resolve(cohort).members, frozenset({1, 7}))
        calls = self.rules.calls
        self.cohorts.delete(self.cohorts.create('Other', CohortKind.DYNAMIC, Definition(2, None)).ref.id)
        self.cohorts.resolve(cohort)
        self.assertEqual(self.rules.calls, calls + 2)

    def test_a_concept_revision_change_expires_cached_members(self) -> None:
        cohort = self.cohorts.create('Girls', CohortKind.DYNAMIC, Definition(2, GIRLS)).ref.id
        self.cohorts.resolve(cohort)
        calls = self.rules.calls
        self.cohorts.resolve(cohort)
        self.assertEqual(self.rules.calls, calls)
        self.rules.concepts_revision = 1
        self.cohorts.resolve(cohort)
        self.assertEqual(self.rules.calls, calls + 1)

    def test_delete(self) -> None:
        cohort = self.cohorts.create('Girls', CohortKind.SNAPSHOT, Definition(2, GIRLS)).ref.id
        self.cohorts.delete(cohort)
        with self.assertRaises(CohortNotFound):
            self.cohorts.get(cohort)
        with self.assertRaises(CohortNotFound):
            self.cohorts.delete(cohort)

    def test_from_document_errors_are_value_errors(self) -> None:
        with self.assertRaises(PredicateDocumentError):
            self.rules.from_document(UNREADABLE)


if __name__ == '__main__':
    unittest.main()
