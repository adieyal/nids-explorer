"""Counts concept values per comparison group in DuckDB, over the concept relation compiled from a value plan."""

from __future__ import annotations

from collections.abc import Mapping

import duckdb

from explorer.modules.concepts import MissingReason, ValuePlan
from explorer.modules.distributions import Counts, GroupCounts, Outcome
from explorer.persistence.duckdb.concepts.values import concept_value, relation


class DuckDbValueCounts:
    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection

    def counts(self, plan: ValuePlan, persons: frozenset[int] | None, current: int | None) -> Counts:
        population = relation(plan, persons)
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                f"""SELECT source, missing_reason IS NULL AS usable, CASE WHEN missing_reason IS NULL THEN value END,
                       count(*), min(record) AS first
                FROM ({population.sql}) GROUP BY ALL ORDER BY source, first""",
                dict(population.parameters),
            ).fetchall()
            record = None
            if current is not None:
                everyone = relation(plan, None)
                record = cursor.execute(
                    f'SELECT id, value, state, missing_reason, source FROM ({everyone.sql}) WHERE id = $current',
                    {**everyone.parameters, 'current': current},
                ).fetchone()
        values: dict[str, dict[float, int]] = {}
        unusable: dict[str, int] = {}
        for source, usable, value, count, _ in rows:
            group = plan.sources[int(source)].group
            values.setdefault(group, {})
            unusable.setdefault(group, 0)
            if usable:
                values[group][float(value)] = values[group].get(float(value), 0) + int(count)
            else:
                unusable[group] += int(count)
        groups = tuple(GroupCounts(group, values[group], unusable[group]) for group in values)
        return Counts(groups, concept_value(plan, record) if record is not None else None)

    def outcomes(self, plan: ValuePlan) -> Mapping[Outcome, int]:
        population = relation(plan, None)
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                f'SELECT state, missing_reason, count(*) FROM ({population.sql}) GROUP BY ALL',
                dict(population.parameters),
            ).fetchall()
        return {
            (
                str(state) if state is not None else None,
                MissingReason(str(reason)) if reason is not None else None,
            ): int(count)
            for state, reason, count in rows
        }
