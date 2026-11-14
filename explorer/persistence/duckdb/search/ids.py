"""Finds people and household snapshots by ID prefix, for search."""

from __future__ import annotations

from bisect import bisect_left
from threading import Lock

import duckdb

from explorer.modules.search import HouseholdEntry, PersonEntry

EARLIEST_BIRTH_YEAR = 1880
LATEST_BIRTH_YEAR = 2016
ID_DIGITS = 6

type PersonRow = tuple[int, int | None, int | None, tuple[int, ...]]
type HouseholdRow = tuple[int, int, int | None]


class DuckDbIdIndex:
    """Reads every person and household snapshot once per process, on first use: the survey is fixed while the app
    runs, and search asks on every keystroke, where a scan costs milliseconds and a bisection microseconds. Every ID has
    six digits (docs/design/phase7.md §1.1), so a prefix names one ID range; loading refuses data that breaks this."""

    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection
        self._lock = Lock()
        self._people: tuple[tuple[int, ...], tuple[PersonRow, ...]] | None = None
        self._households: tuple[tuple[int, ...], tuple[HouseholdRow, ...]] | None = None

    def people(self, prefix: str, limit: int) -> tuple[PersonEntry, ...]:
        pids, rows = self._loaded_people()
        start, stop = _span(pids, prefix)
        return tuple(PersonEntry(*row) for row in rows[start : min(stop, start + limit)])

    def households(self, prefix: str, limit: int) -> tuple[HouseholdEntry, ...]:
        hhids, rows = self._loaded_households()
        start, stop = _span(hhids, prefix)
        return tuple(HouseholdEntry(*row) for row in rows[start : min(stop, start + limit)])

    def warm(self) -> None:
        self._loaded_people()
        self._loaded_households()

    def _loaded_people(self) -> tuple[tuple[int, ...], tuple[PersonRow, ...]]:
        with self._lock:
            if self._people is None:
                self._people = self._read_people()
            return self._people

    def _loaded_households(self) -> tuple[tuple[int, ...], tuple[HouseholdRow, ...]]:
        with self._lock:
            if self._households is None:
                self._households = self._read_households()
            return self._households

    def _read_people(self) -> tuple[tuple[int, ...], tuple[PersonRow, ...]]:
        with self._connection.cursor() as cursor:
            rows = cursor.execute(
                """SELECT pid,
                       arg_max(best_gen, wave) FILTER (WHERE best_gen IS NOT NULL),
                       arg_max(best_dob_y, wave) FILTER (WHERE best_dob_y BETWEEN $earliest AND $latest),
                       bit_or(1 << (wave - 1))::INTEGER
                FROM person_wave WHERE pid IN (SELECT pid FROM persons)
                GROUP BY pid ORDER BY pid""",
                {'earliest': EARLIEST_BIRTH_YEAR, 'latest': LATEST_BIRTH_YEAR},
            ).fetchall()
        # Waves come as a bit set (a list aggregate keeps tens of MB in DuckDB); the few distinct wave tuples and birth
        # years are shared between rows.
        waves = {
            bits: tuple(wave for wave in range(1, 9) if bits >> (wave - 1) & 1) for bits in {row[3] for row in rows}
        }
        years: dict[int | None, int | None] = {}
        people = tuple(
            (int(pid), gender, years.setdefault(born, born), waves[bits]) for pid, gender, born, bits in rows
        )
        return _checked(tuple(row[0] for row in people), 'pid'), people

    def _read_households(self) -> tuple[tuple[int, ...], tuple[HouseholdRow, ...]]:
        with self._connection.cursor() as cursor:
            rows = cursor.execute('SELECT wave, hhid, hhsizer FROM household_wave ORDER BY hhid').fetchall()
        households = tuple((int(wave), int(hhid), residents) for wave, hhid, residents in rows)
        return _checked(tuple(row[1] for row in households), 'hhid'), households


def _checked(ids: tuple[int, ...], name: str) -> tuple[int, ...]:
    """`ids`, ascending; raises if one is not six digits or one repeats, as a prefix would then not name a range."""
    if any(not 10 ** (ID_DIGITS - 1) <= value < 10**ID_DIGITS for value in ids) or len(set(ids)) != len(ids):
        raise ValueError(f'Search expects every {name} to be a unique six-digit number.')
    return ids


def _span(ids: tuple[int, ...], prefix: str) -> tuple[int, int]:
    """The positions in the ascending six-digit `ids` of those that start with the digits `prefix`."""
    if not (prefix.isascii() and prefix.isdigit()) or len(prefix) > ID_DIGITS:
        return (0, 0)
    scale = 10 ** (ID_DIGITS - len(prefix))
    first = int(prefix) * scale
    return bisect_left(ids, first), bisect_left(ids, first + scale)
