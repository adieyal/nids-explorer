"""Saved views: parameter validation, the facade and the sqlite store, on temporary files only."""

from pathlib import Path
import sqlite3
import tempfile
import unittest

from explorer.composition import build_concepts, connect
from explorer.modules.concepts import Concept, ConceptNotFound, ConceptsFacade
from explorer.modules.rules import Issue
from explorer.modules.views import InvalidView, ViewConflict, ViewNotFound, ViewPage, ViewsFacade
from explorer.persistence.sqlite.views import SqliteViewStore
from tests.user_concepts import temp_store_path

CONCEPTS = build_concepts(connect(), temp_store_path())


class Concepts:
    """The curated concepts, less those marked removed."""

    def __init__(self, concepts: ConceptsFacade) -> None:
        self.concepts = concepts
        self.removed: set[str] = set()

    def get_concept(self, key: str) -> Concept:
        if key in self.removed:
            raise ConceptNotFound(key)
        return self.concepts.get_concept(key)


class ViewsTestCase(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / 'cohorts.sqlite'
        self.store = SqliteViewStore(self.path)
        self.concepts = Concepts(CONCEPTS)
        self.views = ViewsFacade.from_ports(store=self.store, concepts=self.concepts)


class ValidationTests(ViewsTestCase):
    def problems(self, *params: tuple[str, str]) -> tuple[Issue, ...]:
        with self.assertRaises(InvalidView) as caught:
            self.views.create('View', ViewPage.OVERVIEW, params)
        return caught.exception.issues

    def test_valid_overview_params(self) -> None:
        for params in (
            (),
            (('wave', '2'),),
            (('c', ''),),
            (('c', 'age'), ('wave', '4'), ('c', 'employment_status:by=gender'), ('c', 'adult.a_marstt')),
            tuple(('c', 'age') for _ in range(12)),
        ):
            with self.subTest(params=params):
                view = self.views.create(f'View {len(self.views.list(None))}', ViewPage.OVERVIEW, params)
                self.assertEqual((view.params, view.issues), (params, ()))

    def test_keys(self) -> None:
        self.assertEqual(
            self.problems(('cohort', 'abc'), ('f', 'gender:female'), ('f', 'age:..17'), ('view', 'x')),
            (
                Issue(None, "'cohort' is not a view parameter of the overview page."),
                Issue(None, "'f' is not a view parameter of the overview page."),
                Issue(None, "'view' is not a view parameter of the overview page."),
            ),
        )

    def test_wave(self) -> None:
        self.assertEqual(self.problems(('wave', '5')), (Issue(None, "Choose a wave from 1 to 4, not '5'."),))
        self.assertEqual(self.problems(('wave', '02')), (Issue(None, "Choose a wave from 1 to 4, not '02'."),))
        self.assertEqual(self.problems(('wave', '1'), ('wave', '2')), (Issue(None, 'A view holds at most one wave.'),))

    def test_charts(self) -> None:
        self.assertEqual(
            self.problems(*(('c', 'age') for _ in range(13))), (Issue(None, 'A view holds at most 12 charts.'),)
        )
        self.assertEqual(
            self.problems(('c', ''), ('c', 'age')),
            (Issue(None, 'An empty chart means no charts, so it must be the only one.'),),
        )
        self.assertEqual(self.problems(('c', 'age:gender')), (Issue(None, "'age:gender' is not a chart."),))

    def test_unknown_concepts(self) -> None:
        self.assertEqual(
            self.problems(('c', 'nothing_here'), ('c', 'age:by=adult.a_gone'), ('c', 'nothing_here:by=age')),
            (
                Issue('nothing_here', "No concept is called 'nothing_here'."),
                Issue('adult.a_gone', "No concept is called 'adult.a_gone'."),
            ),
        )

    def test_the_reserved_transitions_page_has_no_views_yet(self) -> None:
        with self.assertRaises(InvalidView) as caught:
            self.views.create('Flows', ViewPage.TRANSITIONS, ())
        self.assertEqual(caught.exception.issues, (Issue(None, 'The transitions page has no saved views yet.'),))

    def test_names(self) -> None:
        for name in ('', '  ', 'x' * 81):
            with self.subTest(name=name), self.assertRaises(InvalidView):
                self.views.create(name, ViewPage.OVERVIEW, ())
        self.assertEqual(self.views.create('  Mine ', ViewPage.OVERVIEW, ()).name, 'Mine')
        with self.assertRaises(ViewConflict):
            self.views.create('MINE', ViewPage.OVERVIEW, ())


class FacadeTests(ViewsTestCase):
    def test_create_get_update_list_and_delete(self) -> None:
        first = self.views.create('Ages', ViewPage.OVERVIEW, (('c', 'age'),))
        second = self.views.create('Work', ViewPage.OVERVIEW, (('wave', '2'), ('c', 'employment_status')))
        self.assertEqual(len(first.id), 32)
        self.assertEqual(self.views.get(first.id), first)
        self.assertEqual([view.id for view in self.views.list(ViewPage.OVERVIEW)], [second.id, first.id])
        self.assertEqual(self.views.list(ViewPage.TRANSITIONS), ())
        renamed = self.views.update(first.id, name='All ages')
        self.assertEqual((renamed.name, renamed.params), ('All ages', (('c', 'age'),)))
        self.assertGreater(renamed.updated, first.updated)
        changed = self.views.update(first.id, params=(('c', 'age:by=gender'),))
        self.assertEqual((changed.name, changed.params), ('All ages', (('c', 'age:by=gender'),)))
        self.assertEqual([view.id for view in self.views.list(None)], [first.id, second.id])
        self.views.delete(first.id)
        self.assertEqual([view.id for view in self.views.list(None)], [second.id])

    def test_update_errors(self) -> None:
        view = self.views.create('Ages', ViewPage.OVERVIEW, (('c', 'age'),))
        self.views.create('Work', ViewPage.OVERVIEW, ())
        with self.assertRaises(InvalidView):
            self.views.update(view.id)
        with self.assertRaises(InvalidView):
            self.views.update(view.id, params=(('c', 'gone'),))
        with self.assertRaises(ViewConflict):
            self.views.update(view.id, name='work')
        self.assertEqual(self.views.update(view.id, name='AGES').name, 'AGES')
        for call in (
            lambda: self.views.get('missing'),
            lambda: self.views.update('missing', name='x'),
            lambda: self.views.delete('missing'),
        ):
            with self.assertRaises(ViewNotFound):
                call()

    def test_issues_on_read_after_a_concept_disappears(self) -> None:
        view = self.views.create('Marriage', ViewPage.OVERVIEW, (('c', 'marital_status:by=gender'),))
        self.concepts.removed.add('marital_status')
        expected = (Issue('marital_status', "No concept is called 'marital_status'."),)
        self.assertEqual(self.views.get(view.id).issues, expected)
        self.assertEqual(self.views.list(None)[0].issues, expected)
        self.assertEqual(self.views.update(view.id, name='Old marriage').issues, expected)


class StoreTests(ViewsTestCase):
    def test_params_keep_their_order(self) -> None:
        params = (('c', 'gender'), ('wave', '3'), ('c', 'age'))
        stored = self.store.add('Mixed', ViewPage.OVERVIEW, params)
        self.assertEqual(self.store.get(stored.id), stored)
        self.assertEqual(SqliteViewStore(self.path).get(stored.id), stored)
        with sqlite3.connect(self.path) as connection:
            (raw,) = connection.execute('SELECT params FROM saved_view').fetchone()
        self.assertEqual(raw, '[["c", "gender"], ["wave", "3"], ["c", "age"]]')

    def test_names_are_unique_ignoring_case(self) -> None:
        self.store.add('Mine', ViewPage.OVERVIEW, ())
        other = self.store.add('Other', ViewPage.OVERVIEW, ())
        with self.assertRaises(ViewConflict):
            self.store.add('MINE', ViewPage.OVERVIEW, ())
        with self.assertRaises(ViewConflict):
            self.store.replace(other.id, 'mine', ())

    def test_missing_views(self) -> None:
        self.assertIsNone(self.store.get('missing'))
        self.assertIsNone(self.store.replace('missing', 'x', ()))
        self.assertFalse(self.store.remove('missing'))


if __name__ == '__main__':
    unittest.main()
