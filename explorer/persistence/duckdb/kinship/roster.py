"""Reads household rosters, codebooks and the people with a person page from DuckDB, for family graphs."""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
import json

import duckdb

from explorer.modules.kinship import RosterRow


class DuckDbRoster:
    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection
        # Codebooks never change in the read-only survey; a family graph reads eleven of them.
        self._codebook = lru_cache(maxsize=None)(self._read_codebook)

    def roster(self, wave: int, hhid: int) -> tuple[RosterRow, ...]:
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                """SELECT m.pid, m.r_pres, m.r_relhead, m.r_gen, p.best_age_yrs,
                       m.r_mthpid, m.r_fthpid, m.r_parhpid, m.r_marstt, m.r_mar,
                       p.best_mthpid, p.best_fthpid, p.best_marstt
                FROM household_membership m LEFT JOIN person_wave p USING (wave, pid)
                WHERE m.wave = $wave AND m.hhid = $hhid ORDER BY m.pid""",
                {'wave': wave, 'hhid': hhid},
            ).fetchall()
        return tuple(RosterRow(*row) for row in rows)

    def labels(self, wave: int, module: str, field: str) -> Mapping[int, str]:
        return self._codebook(wave, module, field)

    def indexed(self, pids: frozenset[int]) -> frozenset[int]:
        if not pids:
            return frozenset()
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                'SELECT pid FROM persons WHERE pid IN (SELECT unnest($pids::BIGINT[]))', {'pids': sorted(pids)}
            ).fetchall()
        return frozenset(int(pid) for (pid,) in rows)

    def _read_codebook(self, wave: int, module: str, field: str) -> Mapping[int, str]:
        with self._connection.cursor() as cursor:
            row = cursor.execute(
                """SELECT value_labels FROM variable_dictionary
                WHERE wave = $wave AND module = $module AND variable = $field""",
                {'wave': wave, 'module': module, 'field': field},
            ).fetchone()
        if row is None:
            return {}
        return {int(code): str(label) for code, label in json.loads(row[0]).items()}
