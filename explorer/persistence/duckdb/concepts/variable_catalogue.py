"""Reads source-variable entries from the survey's `variable_dictionary` table."""

from __future__ import annotations

from collections.abc import Collection
import json

import duckdb

from explorer.modules.concepts import SourceVariable, SurveyModule


class DuckDbVariableCatalogue:
    """Each entry's wave is the wave it describes. That is the dictionary's `wave`, except for the link file: it is
    released with wave 4, and its per-wave variables name the wave they describe (`w1_ind_outcome` ...)."""

    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection

    def variables(self, columns: Collection[tuple[SurveyModule, str]]) -> tuple[SourceVariable, ...]:
        if not columns:
            return ()
        modules, names = zip(*sorted(columns), strict=True)
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                """
                SELECT CASE WHEN d.module = 'link' AND regexp_matches(d.source_variable, '^w[1-4]_')
                       THEN CAST(d.source_variable[2] AS INTEGER) ELSE d.wave END AS wave,
                       d.module, d.variable, d.value_labels
                FROM variable_dictionary d
                JOIN (SELECT unnest(?) AS module, unnest(?) AS variable) wanted USING (module, variable)
                ORDER BY d.module, d.variable, wave""",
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
