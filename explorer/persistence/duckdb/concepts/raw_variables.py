"""Reads the raw variables automatic concepts are made from: dictionary entries and the values their columns hold."""

from __future__ import annotations

import json

import duckdb

from explorer.modules.concepts import FrozenMap, RawVariable, SurveyModule

from .values import TABLES

# Column types a value plan can read as numbers; text columns (other-specify answers) cannot be concepts. A column of
# type NULL holds no values at all, so every reading of it is missing.
NUMERIC_TYPES = ('SMALLINT', 'INTEGER', 'BIGINT', 'DOUBLE', '"NULL"')


class DuckDbRawVariables:
    """The dictionary is read once, when constructed, and observed values once per column and wave: the survey database
    is read-only. Entry waves follow `DuckDbVariableCatalogue`: the link file's per-wave variables name their wave."""

    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection
        self._variables = self._read_variables()
        self._observed: dict[tuple[SurveyModule, str, int, int], tuple[float, ...]] = {}

    def variables(self) -> tuple[RawVariable, ...]:
        return self._variables

    def observed(self, module: SurveyModule, column: str, wave: int, limit: int) -> tuple[float, ...]:
        key = (module, column, wave, limit)
        if key not in self._observed:
            quoted = '"' + column.replace('"', '""') + '"'
            table = TABLES.get(module, module)
            with self._connection.cursor() as cursor:
                rows = cursor.execute(
                    f'SELECT DISTINCT CAST({quoted} AS DOUBLE) FROM "{table}" '
                    f'WHERE wave = ? AND {quoted} IS NOT NULL ORDER BY 1 DESC LIMIT ?',
                    [wave, limit],
                ).fetchall()
            self._observed[key] = tuple(float(value) for (value,) in rows)
        return self._observed[key]

    def _read_variables(self) -> tuple[RawVariable, ...]:
        tables = {TABLES.get(module, module): module for module in SurveyModule}
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                """
                WITH readable AS (
                    SELECT t.module, c.column_name AS variable
                    FROM information_schema.columns c
                    JOIN (SELECT unnest(?) AS table_name, unnest(?) AS module) t USING (table_name)
                    WHERE c.data_type IN (SELECT unnest(?)))
                SELECT CASE WHEN d.module = 'link' AND regexp_matches(d.source_variable, '^w[1-4]_')
                       THEN CAST(d.source_variable[2] AS INTEGER) ELSE d.wave END AS wave,
                       d.module, d.variable, d.label, d.value_labels
                FROM variable_dictionary d JOIN readable USING (module, variable)
                ORDER BY d.module, d.variable, wave""",
                [list(tables), [str(module) for module in tables.values()], list(NUMERIC_TYPES)],
            ).fetchall()
        return tuple(
            RawVariable(
                int(wave),
                SurveyModule(module),
                str(column),
                str(label),
                FrozenMap((int(code), str(text)) for code, text in json.loads(labels).items()),
            )
            for wave, module, column, label, labels in rows
        )
