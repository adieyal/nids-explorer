"""Reads source-variable entries from the survey's `variable_dictionary` table."""

from __future__ import annotations

from collections.abc import Collection
import json

import duckdb

from explorer.modules.concepts import SourceVariable, SurveyModule


class DuckDbVariableCatalogue:
    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection

    def variables(self, columns: Collection[tuple[SurveyModule, str]]) -> tuple[SourceVariable, ...]:
        if not columns:
            return ()
        modules, names = zip(*sorted(columns), strict=True)
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                """
                SELECT d.wave, d.module, d.variable, d.value_labels
                FROM variable_dictionary d
                JOIN (SELECT unnest(?) AS module, unnest(?) AS variable) wanted USING (module, variable)
                ORDER BY d.module, d.variable, d.wave""",
                [[str(module) for module in modules], list(names)],
            ).fetchall()
        return tuple(
            SourceVariable(
                int(wave),
                SurveyModule(module),
                str(column),
                {int(code): str(label) for code, label in json.loads(labels).items()},
            )
            for wave, module, column, labels in rows
        )
