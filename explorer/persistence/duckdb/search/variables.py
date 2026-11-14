"""Reads one entry per variable-dictionary column from DuckDB, for search."""

from __future__ import annotations

import duckdb

from explorer.modules.search import ColumnEntry


class DuckDbVariableIndex:
    """A column's waves are the waves its entries describe. That is the dictionary's `wave`, except for the link file:
    it is released with wave 4, and its per-wave variables name the wave they describe (`w1_ind_outcome` ...), as the
    automatic concepts read them."""

    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection

    def columns(self) -> tuple[ColumnEntry, ...]:
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                """WITH described AS (
                    SELECT CASE WHEN module = 'link' AND regexp_matches(source_variable, '^w[1-4]_')
                           THEN CAST(source_variable[2] AS INTEGER) ELSE wave END AS described, *
                    FROM variable_dictionary)
                SELECT module, variable, arg_max(label, wave), list(DISTINCT described ORDER BY described)
                FROM described GROUP BY module, variable ORDER BY module, variable"""
            ).fetchall()
        return tuple(
            ColumnEntry(str(module), str(column), str(label), tuple(int(wave) for wave in waves))
            for module, column, label, waves in rows
        )
