"""Whole-wave relations of derived and relation concepts, read once per process and kept in memory.

A derived or relation concept reads its inputs for the whole wave (each input's relation, relatives, the household
graph), whether the statement asks for one person or everyone: tens of milliseconds per plan and wave. Reading such a
concept for one person at a time paid that cost again for every person. This adapter reads each plan's relation for the
whole wave once and hands it to later statements as a data frame registered on their cursor.

The frame keeps the relation exact: the strings are categoricals (DuckDB ENUMs, so that no Python string is made per
row) read back as VARCHAR, and a NaN value is flagged, because a frame's NaN would otherwise come back as NULL.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache
from types import MappingProxyType

import duckdb
import pandas  # type: ignore[import-untyped]  # pandas ships no type hints

from explorer.modules.concepts import Entity, ValuePlan
from explorer.persistence.duckdb.concepts.values import Parameter, Relation, relation

# Keyed on the plan alone. The survey is read-only and a plan carries its concept's whole definition (inputs, sources,
# codes, range), so the same key always reads the same rows; an edited concept compiles to a different plan, hence a
# different key, in every process.
RELATION_CACHE = 128  # a whole-wave relation of about 40,000 people is under 1 MB
WARM_THREADS = 8  # DuckDB releases the GIL while it computes a relation

type Frames = dict[str, pandas.DataFrame]
"""The frames a statement reads, by the name it reads each under."""

type Seeds = Mapping[ValuePlan, pandas.DataFrame]
"""Frames read by another process for the same survey, by plan (see `warm`)."""


class MaterialisedRelations:
    def __init__(self, connection: duckdb.DuckDBPyConnection, seeds: Seeds = MappingProxyType({})) -> None:
        """`seeds` are kept as well as, and outside the bound of, the frames read here: they are keyed on the plan too,
        so a seed this process never asks for is only unused memory."""
        self._connection = connection
        self._seeds = seeds
        self._read = lru_cache(maxsize=RELATION_CACHE)(self._read_frame)

    def warm(self, plans: Iterable[ValuePlan]) -> dict[ValuePlan, pandas.DataFrame]:
        """Reads the frames of the derived and relation plans among `plans` concurrently, so that later statements find
        them cached, and returns them, so that another process can be seeded with them."""
        wanted = [plan for plan in dict.fromkeys(plans) if plan.collected and _materialised(plan)]
        with ThreadPoolExecutor(max_workers=WARM_THREADS, thread_name_prefix='relations-warm') as pool:
            return dict(zip(wanted, pool.map(self._frame, wanted), strict=True))

    def people_by_state(self, plan: ValuePlan) -> dict[str, frozenset[int]]:
        """The ids holding each state in the whole wave, read from the plan's cached frame (any collected plan)."""
        frame = self._frame(plan)
        if not isinstance(frame['state'].dtype, pandas.CategoricalDtype):
            return {}  # the relation holds no state (see `_categorical`)
        codes = frame['state'].cat.codes.to_numpy()
        ids = frame['id'].to_numpy()
        return {
            str(state): frozenset(ids[codes == code].tolist())
            for code, state in enumerate(frame['state'].cat.categories)
        }

    def relation(self, plan: ValuePlan, persons: frozenset[int] | None, prefix: str, frames: Frames) -> Relation:
        """The same rows as `values.relation(plan, persons, prefix)`. A collected derived or relation plan reads its
        cached whole-wave frame, which the caller registers on its cursor under the name added to `frames` (see
        `register`)."""
        if not plan.collected or not _materialised(plan):
            return relation(plan, persons, prefix)
        name = f'{prefix}materialised'
        frames[name] = self._frame(plan)
        parameters: dict[str, Parameter] = {f'{prefix}wave': plan.wave}
        scope = ''
        if persons is not None:
            parameters[f'{prefix}persons'] = sorted(persons)
            members = f'SELECT unnest(${prefix}persons::BIGINT[])'
            scope = (
                f' WHERE id IN ({members})'
                if plan.entity is Entity.PERSON
                else f' WHERE id IN (SELECT hhid FROM person_wave WHERE wave = ${prefix}wave AND pid IN ({members}))'
            )
        # A derived or relation concept has no source and no record (see `derived.relation`, `relational.relation`).
        sql = (
            f"SELECT id, ${prefix}wave AS wave, CASE WHEN nan THEN 'NaN'::DOUBLE ELSE value END AS value, "
            'state::VARCHAR AS state, missing_reason::VARCHAR AS missing_reason, NULL::INTEGER AS source, '
            f'NULL::BIGINT AS record FROM {name}{scope}'
        )
        return Relation(sql, parameters)

    def _frame(self, plan: ValuePlan) -> pandas.DataFrame:
        seeded = self._seeds.get(plan)
        return seeded if seeded is not None else self._read(plan)

    def _read_frame(self, plan: ValuePlan) -> pandas.DataFrame:
        compiled = relation(plan, None)
        with self._connection.cursor() as cursor:  # the temporary table lives as long as the cursor
            cursor.execute(
                'CREATE TEMPORARY TABLE relation AS SELECT id, CASE WHEN NOT isnan(value) THEN value END AS value, '
                f'coalesce(isnan(value), FALSE) AS nan, state, missing_reason FROM ({compiled.sql})',
                dict(compiled.parameters),
            )
            states = _categorical(cursor, 'state')
            reasons = _categorical(cursor, 'missing_reason')
            return cursor.execute(f'SELECT id, value, nan, {states}, {reasons} FROM relation').df()


def _materialised(plan: ValuePlan) -> bool:
    return plan.derivation is not None or plan.relation is not None


def _categorical(cursor: duckdb.DuckDBPyConnection, column: str) -> str:
    """The temporary relation's `column` as an ENUM of the strings it holds, or as a NULL string when it holds none."""
    rows = cursor.execute(f'SELECT DISTINCT {column} FROM relation WHERE {column} IS NOT NULL').fetchall()
    found = [str(row[0]) for row in rows]
    if not found:
        return f'NULL::VARCHAR AS {column}'
    labels = ', '.join("'" + label.replace("'", "''") + "'" for label in sorted(found))
    return f'CAST({column} AS ENUM({labels})) AS {column}'


def register(cursor: duckdb.DuckDBPyConnection, frames: Frames) -> None:
    """Registers the frames that `MaterialisedRelations.relation` named, before the statement that reads them runs."""
    for name, frame in frames.items():
        cursor.register(name, frame)
