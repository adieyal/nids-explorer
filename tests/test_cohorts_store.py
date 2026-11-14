"""The sqlite cohort store and the migration of the legacy `cohorts` table, on temporary files only."""

from collections.abc import Mapping
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from explorer.composition import _legacy_filters, build_cohorts, build_concepts, build_rules, connect
from explorer.modules.cohorts import (
    Change,
    CohortConflict,
    CohortKind,
    FromDefinition,
    NewCohort,
    NewVersion,
    SetOperation,
    StaleVersion,
    Status,
    StoredFromDefinition,
    StoredFromSetOperation,
    VersionRef,
)
from explorer.modules.rules import InStates, RulesFacade, ViewWave
from explorer.persistence.sqlite.cohort_schema import StoreMigrationError, backup_path, migrate
from explorer.persistence.sqlite.cohorts import SqliteCohortStore
from explorer.persistence.sqlite.domains import SqliteDomainStore
from tests.user_concepts import temp_store_path

LEGACY_SCHEMA = """CREATE TABLE IF NOT EXISTS cohorts (
    id TEXT PRIMARY KEY,name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    baseline TEXT NOT NULL,members TEXT NOT NULL,member_count INTEGER NOT NULL,created TEXT NOT NULL)"""
# The shape of the one cohort in the real store: legacy filter parameters.
LEGACY_ROW = (
    '69291804e21e4403ab7c47f479f94931',
    '20-30 year-old men',
    '{"wave": "1", "gender": "1", "employment": "all", "outcome": "all", "age_min": "20", "age_max": "30"}',
    '[3, 1, 2, 2]',
    4,
    '2026-11-12T18:26:01.426814+00:00',
)
CURRENT_ROW = (
    'a1b2c3',
    'Married at wave 2',
    '{"wave": 2, "filters": ["marital_status:married", "age:..<18|employment_status:employed"]}',
    '[10, 30, 20]',
    3,
    '2026-11-13T08:00:00+00:00',
)
GIRLS = InStates('gender', ('female',), ViewWave())


def rules() -> RulesFacade:
    survey = connect()
    return build_rules(survey, build_concepts(survey, temp_store_path()))


RULES = rules()


def write_v0(path: Path, rows: tuple[tuple[object, ...], ...]) -> None:
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(LEGACY_SCHEMA)
        connection.executemany('INSERT INTO cohorts VALUES (?, ?, ?, ?, ?, ?)', rows)
        connection.commit()


def query(path: Path, sql: str) -> list[tuple[object, ...]]:
    with closing(sqlite3.connect(f'file:{path}?mode=ro', uri=True)) as connection:
        return [tuple(row) for row in connection.execute(sql).fetchall()]


def tables(path: Path) -> set[str]:
    return {str(row[0]) for row in query(path, "SELECT name FROM sqlite_master WHERE type = 'table'")}


class TemporaryStore(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'cohorts.sqlite'


class StoreTests(TemporaryStore):
    def setUp(self) -> None:
        super().setUp()
        migrate(self.path, _legacy_filters, RULES)
        self.store = SqliteCohortStore(self.path)

    def dynamic(self, name: str, wave: int = 2) -> str:
        first = NewVersion(wave, RULES.to_document(GIRLS), Change.CREATED, None)
        return self.store.add(NewCohort(name, CohortKind.DYNAMIC, first, None, None)).id

    def test_add_get_rename_and_list(self) -> None:
        cohort_id = self.dynamic('Girls')
        stored = self.store.get(cohort_id)
        assert stored is not None
        self.assertEqual(len(cohort_id), 32)
        self.assertEqual((stored.name, stored.kind, stored.version, stored.member_count), ('Girls', 'dynamic', 1, None))
        self.assertEqual(stored.current.predicate, RULES.to_document(GIRLS))
        self.assertEqual(
            (stored.current.wave, stored.current.change, stored.created), (2, Change.CREATED, stored.updated)
        )
        other = self.dynamic('Other')
        self.assertEqual([cohort.id for cohort in self.store.all()], [other, cohort_id])
        renamed = self.store.rename(cohort_id, 'Young women')
        assert renamed is not None
        self.assertEqual((renamed.name, renamed.version), ('Young women', 1))
        self.assertGreater(renamed.updated, stored.updated)
        self.assertEqual([cohort.id for cohort in self.store.all()], [cohort_id, other])
        self.assertIsNone(self.store.rename('missing', 'x'))
        self.assertIsNone(self.store.get('missing'))
        with self.assertRaises(KeyError):
            self.store.members(cohort_id)

    def test_snapshots_keep_members_and_origins(self) -> None:
        operands = (VersionRef('a', 'A', 3), VersionRef('b', 'B', 1))
        origins = (
            StoredFromDefinition(2, RULES.to_document(GIRLS), VersionRef('s', 'Source', 2)),
            StoredFromDefinition(1, None, None),
            StoredFromSetOperation(SetOperation.DIFFERENCE, operands),
        )
        for number, origin in enumerate(origins):
            with self.subTest(origin=origin):
                first = NewVersion(2, None, Change.CREATED, None)
                stored = self.store.add(NewCohort(f'S{number}', CohortKind.SNAPSHOT, first, (1, 5, 9), origin))
                self.assertEqual((stored.origin, stored.member_count), (origin, 3))
                self.assertEqual(self.store.members(stored.id), (1, 5, 9))
        with self.assertRaises(ValueError):
            self.store.add(NewCohort('Bad', CohortKind.SNAPSHOT, NewVersion(2, None, Change.CREATED, None), None, None))

    def test_add_version_checks_the_expected_version(self) -> None:
        cohort_id = self.dynamic('Girls')
        edited = self.store.add_version(cohort_id, 1, NewVersion(3, None, Change.EDITED, None))
        assert edited is not None
        self.assertEqual((edited.version, edited.current.wave, edited.current.predicate), (2, 3, None))
        with self.assertRaises(StaleVersion) as caught:
            self.store.add_version(cohort_id, 1, NewVersion(4, None, Change.EDITED, None))
        self.assertEqual(caught.exception.current, 2)
        restored = self.store.add_version(cohort_id, 2, NewVersion(2, 'doc', Change.RESTORED, 1))
        assert restored is not None
        self.assertEqual(
            [(v.version, v.wave, v.change, v.from_version) for v in self.store.versions(cohort_id)],
            [(3, 2, Change.RESTORED, 1), (2, 3, Change.EDITED, None), (1, 2, Change.CREATED, None)],
        )
        self.assertIsNone(self.store.add_version('missing', 1, NewVersion(2, None, Change.EDITED, None)))

    def test_names_are_unique_ignoring_case(self) -> None:
        self.dynamic('Girls')
        other = self.dynamic('Other')
        with self.assertRaises(CohortConflict):
            self.dynamic('GIRLS')
        with self.assertRaises(CohortConflict):
            self.store.rename(other, 'girls')
        self.assertEqual(len(self.store.all()), 2)

    def test_delete_cascades(self) -> None:
        first = NewVersion(2, None, Change.CREATED, None)
        origin = StoredFromDefinition(2, None, None)
        snapshot = self.store.add(NewCohort('S', CohortKind.SNAPSHOT, first, (1,), origin)).id
        self.store.add_version(snapshot, 1, NewVersion(3, None, Change.EDITED, None))
        self.assertTrue(self.store.remove(snapshot))
        self.assertFalse(self.store.remove(snapshot))
        for table in ('cohort', 'cohort_version', 'cohort_snapshot'):
            self.assertEqual(query(self.path, f'SELECT count(*) FROM {table}'), [(0,)])


class MigrationTests(TemporaryStore):
    def test_legacy_cohorts_become_snapshots(self) -> None:
        write_v0(self.path, (LEGACY_ROW, CURRENT_ROW))
        SqliteDomainStore(self.path).add('Money', ('household_income',), None)
        original = self.path.read_bytes()
        migrate(self.path, _legacy_filters, RULES)
        self.assertEqual(backup_path(self.path).read_bytes(), original)
        self.assertEqual(query(self.path, 'PRAGMA user_version'), [(1,)])
        self.assertEqual(len(query(self.path, 'SELECT * FROM cohorts_v0')), 2)
        self.assertNotIn('cohorts', tables(self.path))
        self.assertEqual(query(self.path, 'SELECT name FROM domains'), [('Money',)])
        store = SqliteCohortStore(self.path)
        legacy, current = store.get(LEGACY_ROW[0]), store.get(CURRENT_ROW[0])
        assert legacy is not None and current is not None
        for stored, row, members in ((legacy, LEGACY_ROW, (1, 2, 3)), (current, CURRENT_ROW, (10, 20, 30))):
            self.assertEqual((stored.name, stored.kind, stored.version), (row[1], CohortKind.SNAPSHOT, 1))
            self.assertEqual((stored.created, stored.updated), (row[5], row[5]))
            self.assertEqual((stored.current.change, stored.current.predicate), (Change.IMPORTED, None))
            self.assertEqual((store.members(stored.id), stored.member_count), (members, len(members)))
        self.assertEqual(
            legacy.origin,
            StoredFromDefinition(1, RULES.to_document(RULES.parse_filters(['gender:male', 'age:20..30'])), None),
        )
        texts = ['marital_status:married', 'age:..<18|employment_status:employed']
        self.assertEqual(current.origin, StoredFromDefinition(2, RULES.to_document(RULES.parse_filters(texts)), None))
        self.assertEqual(current.current.wave, 2)

    def test_rerunning_is_a_no_op(self) -> None:
        write_v0(self.path, (LEGACY_ROW,))
        migrate(self.path, _legacy_filters, RULES)
        migrated, backup = self.path.read_bytes(), backup_path(self.path).read_bytes()
        migrate(self.path, _legacy_filters, RULES)
        self.assertEqual((self.path.read_bytes(), backup_path(self.path).read_bytes()), (migrated, backup))

    def test_a_failure_rolls_everything_back(self) -> None:
        write_v0(self.path, (CURRENT_ROW, LEGACY_ROW))

        def failing(fields: Mapping[str, str]) -> tuple[int, tuple[str, ...]]:
            raise ValueError(f'cannot read {fields["wave"]}')

        with self.assertRaises(StoreMigrationError) as caught:
            migrate(self.path, failing, RULES)
        self.assertIn(LEGACY_ROW[0], str(caught.exception))
        self.assertEqual(query(self.path, 'PRAGMA user_version'), [(0,)])
        self.assertEqual(tables(self.path), {'cohorts'})
        self.assertEqual(len(query(self.path, 'SELECT * FROM cohorts')), 2)
        migrate(self.path, _legacy_filters, RULES)
        self.assertEqual(len(SqliteCohortStore(self.path).all()), 2)

    def test_a_newer_store_is_refused(self) -> None:
        with closing(sqlite3.connect(self.path)) as connection:
            connection.execute('PRAGMA user_version = 2')
        with self.assertRaises(StoreMigrationError):
            migrate(self.path, _legacy_filters, RULES)

    def test_a_new_store_needs_no_backup(self) -> None:
        migrate(self.path, _legacy_filters, RULES)
        self.assertEqual(tables(self.path), {'cohort', 'cohort_version', 'cohort_snapshot'})
        self.assertFalse(backup_path(self.path).exists())

    def test_an_empty_legacy_table_is_kept_without_a_backup(self) -> None:
        write_v0(self.path, ())
        migrate(self.path, _legacy_filters, RULES)
        self.assertIn('cohorts_v0', tables(self.path))
        self.assertFalse(backup_path(self.path).exists())

    def test_build_cohorts_migrates_then_serves(self) -> None:
        write_v0(self.path, (CURRENT_ROW,))
        cohorts = build_cohorts(RULES, self.path)
        (summary,) = cohorts.list()
        self.assertEqual((summary.ref.id, summary.status, summary.count), (CURRENT_ROW[0], Status.OK, 3))
        detail = cohorts.get(CURRENT_ROW[0])
        assert isinstance(detail.origin, FromDefinition) and detail.origin.definition is not None
        self.assertEqual(detail.origin.definition.wave, 2)
        self.assertEqual(cohorts.resolve(CURRENT_ROW[0]).members, frozenset({10, 20, 30}))
        self.assertEqual(json.loads(query(self.path, 'SELECT members FROM cohort_snapshot')[0][0]), [10, 20, 30])


if __name__ == '__main__':
    unittest.main()
