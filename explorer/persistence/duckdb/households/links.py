"""Reads household continuity links (`household_transitions`) from DuckDB."""

from __future__ import annotations

from collections.abc import Mapping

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

    def all_links(self) -> tuple[Link, ...]:
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                """SELECT from_wave, from_hhid, to_wave, to_hhid, shared_residents FROM household_transitions
                ORDER BY from_wave, from_hhid, to_wave, to_hhid"""
            ).fetchall()
        return tuple(
            Link(int(from_wave), int(from_hhid), int(to_wave), int(to_hhid), int(shared))
            for from_wave, from_hhid, to_wave, to_hhid, shared in rows
        )

    def residents(self, households: frozenset[tuple[int, int]]) -> Mapping[tuple[int, int], tuple[int, ...]]:
        pairs = [{'wave': wave, 'hhid': hhid} for wave, hhid in sorted(households)]
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                """SELECT w.wave, w.hhid, coalesce(list(m.pid ORDER BY m.pid) FILTER (WHERE m.pid IS NOT NULL), [])
                FROM household_wave w
                LEFT JOIN (
                    SELECT DISTINCT wave, hhid, pid FROM household_membership WHERE r_pres = 1 AND hhid > 0 AND pid > 0
                ) m ON m.wave = w.wave AND m.hhid = w.hhid
                WHERE (w.wave, w.hhid) IN (SELECT (p.wave, p.hhid) FROM (SELECT unnest($pairs) AS p))
                GROUP BY w.wave, w.hhid""",
                {'pairs': pairs},
            ).fetchall()
        return {(int(wave), int(hhid)): tuple(int(pid) for pid in pids) for wave, hhid, pids in rows}
