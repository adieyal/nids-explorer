"""Reads household continuity links (`household_transitions`) from DuckDB."""

from __future__ import annotations

import duckdb

from explorer.modules.households import Link


class DuckDbHouseholdLinks:
    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection

    def links(self, wave: int, hhid: int) -> tuple[Link, ...]:
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                """SELECT from_wave, from_hhid, to_wave, to_hhid, shared_residents FROM household_transitions
                WHERE (from_wave = $wave AND from_hhid = $hhid) OR (to_wave = $wave AND to_hhid = $hhid)
                ORDER BY from_wave, from_hhid, to_wave, to_hhid""",
                {'wave': wave, 'hhid': hhid},
            ).fetchall()
        return tuple(
            Link(int(from_wave), int(from_hhid), int(to_wave), int(to_hhid), int(shared))
            for from_wave, from_hhid, to_wave, to_hhid, shared in rows
        )
