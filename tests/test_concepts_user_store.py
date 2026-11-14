"""The sqlite user concept store (docs/design/phase5.md §5.6), on temporary files only."""

from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from explorer.composition import _legacy_filters
from explorer.modules.concepts import ConceptConflict, NewConcept
from explorer.persistence.sqlite.cohort_schema import migrate
from explorer.persistence.sqlite.user_concepts import SqliteUserConceptStore
from tests.test_cohorts_store import LEGACY_ROW, RULES, query, tables, write_v0

DOCUMENT = '{"kind": "formula", "expression": {"kind": "number", "value": 1}}'


def new(key: str, title: str = 'A concept', unit: str | None = None, note: str = '') -> NewConcept:
    return NewConcept(key, title, unit, note, DOCUMENT)


class TemporaryStore(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'cohorts.sqlite'


class StoreTests(TemporaryStore):
    def setUp(self) -> None:
        super().setUp()
        self.store = SqliteUserConceptStore(self.path)

    def test_an_empty_store_has_no_concepts_and_revision_zero(self) -> None:
        self.assertEqual((self.store.all(), self.store.get('my.a'), self.store.revision()), ((), None, 0))

    def test_add_and_get_keep_every_field_and_a_null_unit(self) -> None:
        added = self.store.add(new('my.b', 'Bee', None, 'a note'))
        self.assertEqual(
            (added.key, added.title, added.unit, added.note, added.definition),
            ('my.b', 'Bee', None, 'a note', DOCUMENT),
        )
        self.assertEqual(added.created, added.updated)
        self.assertEqual(self.store.get('my.b'), added)
        self.assertEqual(self.store.add(new('my.c', unit='per month')).unit, 'per month')

    def test_all_is_in_key_order(self) -> None:
        for key in ('my.b', 'my.c', 'my.a'):
            self.store.add(new(key))
        self.assertEqual([concept.key for concept in self.store.all()], ['my.a', 'my.b', 'my.c'])

    def test_a_taken_key_is_a_conflict_and_changes_nothing(self) -> None:
        self.store.add(new('my.a', 'First'))
        before = self.store.revision()
        with self.assertRaises(ConceptConflict) as caught:
            self.store.add(new('my.a', 'Second'))
        self.assertEqual(caught.exception.key, 'my.a')
        stored = self.store.get('my.a')
        assert stored is not None
        self.assertEqual((stored.title, self.store.revision()), ('First', before))

    def test_replace_keeps_the_key_and_creation_time(self) -> None:
        added = self.store.add(new('my.a', 'First', None, 'old'))
        replaced = self.store.replace('my.a', new('my.a', 'Second', 'per head', 'new'))
        assert replaced is not None
        self.assertEqual(
            (replaced.key, replaced.title, replaced.unit, replaced.note, replaced.created),
            ('my.a', 'Second', 'per head', 'new', added.created),
        )
        self.assertGreater(replaced.updated, added.updated)
        self.assertEqual(self.store.get('my.a'), replaced)
        self.assertIsNone(self.store.replace('my.missing', new('my.missing')))
        with self.assertRaises(ValueError):
            self.store.replace('my.a', new('my.other'))

    def test_remove_says_whether_there_was_a_concept(self) -> None:
        self.store.add(new('my.a'))
        self.assertTrue(self.store.remove('my.a'))
        self.assertFalse(self.store.remove('my.a'))
        self.assertEqual(self.store.all(), ())

    def test_every_change_bumps_the_revision_and_nothing_else_does(self) -> None:
        seen = [self.store.revision()]
        self.store.add(new('my.a'))
        seen.append(self.store.revision())
        self.store.replace('my.a', new('my.a', 'Changed'))
        seen.append(self.store.revision())
        self.store.remove('my.a')
        seen.append(self.store.revision())
        self.assertEqual(seen, [0, 1, 2, 3])
        self.store.remove('my.a')
        self.store.replace('my.a', new('my.a'))
        self.store.all()
        self.store.get('my.a')
        self.assertEqual(self.store.revision(), 3)

    def test_the_state_survives_reopening_and_the_revision_row_is_not_duplicated(self) -> None:
        self.store.add(new('my.a'))
        reopened = SqliteUserConceptStore(self.path)
        self.assertEqual(([concept.key for concept in reopened.all()], reopened.revision()), (['my.a'], 1))
        self.assertEqual(query(self.path, 'SELECT count(*) FROM user_concept_revision'), [(1,)])


class SharedStoreTests(TemporaryStore):
    def test_the_tables_are_created_on_an_existing_cohort_store_and_its_schema_version_is_untouched(self) -> None:
        migrate(self.path, _legacy_filters, RULES)
        before = query(self.path, 'PRAGMA user_version')
        store = SqliteUserConceptStore(self.path)
        store.add(new('my.a'))
        self.assertEqual(query(self.path, 'PRAGMA user_version'), before)
        self.assertEqual(before, [(1,)])
        self.assertLessEqual({'cohort', 'user_concept', 'user_concept_revision'}, tables(self.path))

    def test_a_legacy_store_still_migrates_after_the_user_concept_tables_exist(self) -> None:
        write_v0(self.path, (LEGACY_ROW,))
        store = SqliteUserConceptStore(self.path)  # opened before the cohort migration, as the app does
        store.add(new('my.a'))
        migrate(self.path, _legacy_filters, RULES)
        self.assertEqual(query(self.path, 'PRAGMA user_version'), [(1,)])
        self.assertEqual(query(self.path, 'SELECT count(*) FROM cohort'), [(1,)])
        self.assertEqual([concept.key for concept in store.all()], ['my.a'])
        with closing(sqlite3.connect(f'file:{self.path}?mode=ro', uri=True)) as connection:
            self.assertEqual(connection.execute('SELECT revision FROM user_concept_revision').fetchone(), (1,))


if __name__ == '__main__':
    unittest.main()
