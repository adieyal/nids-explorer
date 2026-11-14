"""The cached whole-wave relations (persistence/duckdb/concepts/materialised.py) hold exactly the rows the compiled
relation selects, for everyone and for a set of people, and the same people per state."""

import math
import unittest

from explorer.composition import build_concepts, connect
from explorer.modules.concepts import ValuePlan
from explorer.persistence.duckdb.concepts.materialised import Frames, MaterialisedRelations, register
from explorer.persistence.duckdb.concepts.values import relation
from tests.user_concepts import temp_store_path

# A household formula (numbers, households), a relation concept and person flags reading the previous wave.
CONCEPTS = ('income_per_capita', 'dependency_ratio', 'mother_coresidence', 'event_moved_household', 'event_school_exit')
COLUMNS = 'id, wave, value, state, missing_reason, source, record'


class MaterialisedRelationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection, temp_store_path())
        cls.relations = MaterialisedRelations(cls.connection)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def plans(self) -> list[ValuePlan]:
        return [self.concepts.plan(key, wave) for key in CONCEPTS for wave in self.concepts.bound_waves(key)]

    def compiled_rows(self, plan: ValuePlan, persons: frozenset[int] | None) -> list[tuple[object, ...]]:
        compiled = relation(plan, persons, 'x_')
        with self.connection.cursor() as cursor:
            rows = cursor.execute(f'SELECT {COLUMNS} FROM ({compiled.sql})', dict(compiled.parameters)).fetchall()
        return sorted(rows, key=lambda row: str(row[0]))

    def cached_rows(self, plan: ValuePlan, persons: frozenset[int] | None) -> list[tuple[object, ...]]:
        frames: Frames = {}
        cached = self.relations.relation(plan, persons, 'x_', frames)
        self.assertEqual(len(frames), 1)
        with self.connection.cursor() as cursor:
            register(cursor, frames)
            rows = cursor.execute(f'SELECT {COLUMNS} FROM ({cached.sql})', dict(cached.parameters)).fetchall()
        return sorted(rows, key=lambda row: str(row[0]))

    def assert_same(self, expected: list[tuple[object, ...]], found: list[tuple[object, ...]]) -> None:
        self.assertEqual(len(expected), len(found))
        for left, right in zip(expected, found, strict=True):
            if left != right:  # NaN differs from itself, so compare it by kind
                self.assertEqual(
                    [math.isnan(item) if isinstance(item, float) else item for item in left],
                    [math.isnan(item) if isinstance(item, float) else item for item in right],
                )

    def test_the_cached_relation_holds_the_compiled_rows_for_everyone(self) -> None:
        for plan in self.plans():
            with self.subTest(concept=plan.concept, wave=plan.wave):
                self.assert_same(self.compiled_rows(plan, None), self.cached_rows(plan, None))

    def test_the_cached_relation_is_scoped_to_people_as_the_compiled_one_is(self) -> None:
        for plan in self.plans():
            with self.connection.cursor() as cursor:
                rows = cursor.execute(
                    'SELECT pid FROM person_wave WHERE wave = $wave ORDER BY pid LIMIT 200', {'wave': plan.wave}
                ).fetchall()
            persons = frozenset(int(row[0]) for row in rows[::7]) | {1}  # 1 is nobody
            with self.subTest(concept=plan.concept, wave=plan.wave):
                self.assert_same(self.compiled_rows(plan, persons), self.cached_rows(plan, persons))

    def test_people_by_state_are_the_compiled_relations(self) -> None:
        for plan in self.plans():
            expected: dict[str, set[int]] = {}
            for identifier, _, _, state, *_ in self.compiled_rows(plan, None):
                if state is not None:
                    expected.setdefault(str(state), set()).add(int(str(identifier)))
            with self.subTest(concept=plan.concept, wave=plan.wave):
                self.assertEqual(
                    expected, {key: set(people) for key, people in self.relations.people_by_state(plan).items()}
                )
