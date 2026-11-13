"""Keeps cohorts in the sqlite user store, in the tables `cohort_schema.migrate` creates."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
import uuid

from explorer.modules.cohorts import (
    Change,
    CohortConflict,
    CohortKind,
    NewCohort,
    NewVersion,
    StaleVersion,
    StoredCohort,
    StoredVersion,
)

from .cohort_schema import origin_json, parse_origin

SELECT_COHORT = """SELECT c.id, c.name, c.kind, c.version, c.created, c.updated,
       v.version, v.wave, v.predicate, v.change, v.from_version, v.created,
       s.member_count, s.origin
FROM cohort c
JOIN cohort_version v ON v.cohort_id = c.id AND v.version = c.version
LEFT JOIN cohort_snapshot s ON s.cohort_id = c.id"""
SELECT_VERSION = 'SELECT version, wave, predicate, change, from_version, created FROM cohort_version'


class SqliteCohortStore:
    """One connection per operation with foreign keys on; writes run in `BEGIN IMMEDIATE` transactions. Snapshot
    members are a JSON array; predicates are stored as given and never parsed here."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def all(self) -> tuple[StoredCohort, ...]:
        with self._connect() as connection:
            rows = connection.execute(f'{SELECT_COHORT} ORDER BY c.updated DESC, c.id').fetchall()
        return tuple(_cohort(row) for row in rows)

    def get(self, cohort_id: str) -> StoredCohort | None:
        with self._connect() as connection:
            return _get(connection, cohort_id)

    def members(self, cohort_id: str) -> tuple[int, ...]:
        with self._connect() as connection:
            row = connection.execute('SELECT members FROM cohort_snapshot WHERE cohort_id = ?', [cohort_id]).fetchone()
        if row is None:
            raise KeyError(cohort_id)
        people: object = json.loads(_text(row[0]))
        if not isinstance(people, list):
            raise TypeError(f'cohort {cohort_id} members are not a list')
        return tuple(_int(pid) for pid in people)

    def add(self, cohort: NewCohort) -> StoredCohort:
        if (cohort.kind is CohortKind.SNAPSHOT) != (cohort.members is not None and cohort.origin is not None):
            raise ValueError('a snapshot, and only a snapshot, has members and an origin')
        cohort_id, now = uuid.uuid4().hex, _now()
        with self._write() as connection:
            connection.execute(
                'INSERT INTO cohort (id, name, kind, version, created, updated) VALUES (?, ?, ?, 1, ?, ?)',
                [cohort_id, cohort.name, str(cohort.kind), now, now],
            )
            _insert_version(connection, cohort_id, 1, cohort.first, now)
            if cohort.members is not None and cohort.origin is not None:
                connection.execute(
                    'INSERT INTO cohort_snapshot (cohort_id, members, member_count, origin) VALUES (?, ?, ?, ?)',
                    [cohort_id, json.dumps(list(cohort.members)), len(cohort.members), origin_json(cohort.origin)],
                )
            return _present(_get(connection, cohort_id))

    def rename(self, cohort_id: str, name: str) -> StoredCohort | None:
        with self._write() as connection:
            cursor = connection.execute(
                'UPDATE cohort SET name = ?, updated = ? WHERE id = ?', [name, _now(), cohort_id]
            )
            return _get(connection, cohort_id) if cursor.rowcount == 1 else None

    def add_version(self, cohort_id: str, expected_version: int, version: NewVersion) -> StoredCohort | None:
        now = _now()
        with self._write() as connection:
            cursor = connection.execute(
                'UPDATE cohort SET version = version + 1, updated = ? WHERE id = ? AND version = ?',
                [now, cohort_id, expected_version],
            )
            if cursor.rowcount != 1:
                row = connection.execute('SELECT version FROM cohort WHERE id = ?', [cohort_id]).fetchone()
                if row is None:
                    return None
                raise StaleVersion(cohort_id, _int(row[0]))
            _insert_version(connection, cohort_id, expected_version + 1, version, now)
            return _get(connection, cohort_id)

    def versions(self, cohort_id: str) -> tuple[StoredVersion, ...]:
        with self._connect() as connection:
            rows = connection.execute(
                f'{SELECT_VERSION} WHERE cohort_id = ? ORDER BY version DESC', [cohort_id]
            ).fetchall()
        return tuple(_version(row) for row in rows)

    def remove(self, cohort_id: str) -> bool:
        with self._write() as connection:
            cursor = connection.execute('DELETE FROM cohort WHERE id = ?', [cohort_id])
        return cursor.rowcount == 1

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self._path, isolation_level=None)) as connection:
            connection.execute('PRAGMA foreign_keys = ON')
            yield connection

    @contextmanager
    def _write(self) -> Iterator[sqlite3.Connection]:
        """A transaction committing on success; a taken name raises `CohortConflict`."""
        with self._connect() as connection:
            connection.execute('BEGIN IMMEDIATE')
            try:
                yield connection
                connection.execute('COMMIT')
            except sqlite3.IntegrityError as error:
                connection.execute('ROLLBACK')
                if 'cohort.name' in str(error):
                    raise CohortConflict('A cohort with that name already exists. Choose a different name.') from error
                raise
            except BaseException:
                connection.execute('ROLLBACK')
                raise


def _insert_version(connection: sqlite3.Connection, cohort_id: str, number: int, version: NewVersion, now: str) -> None:
    connection.execute(
        'INSERT INTO cohort_version (cohort_id, version, wave, predicate, change, from_version, created) '
        'VALUES (?, ?, ?, ?, ?, ?, ?)',
        [cohort_id, number, version.wave, version.predicate, str(version.change), version.from_version, now],
    )


def _get(connection: sqlite3.Connection, cohort_id: str) -> StoredCohort | None:
    row = connection.execute(f'{SELECT_COHORT} WHERE c.id = ?', [cohort_id]).fetchone()
    return _cohort(row) if row is not None else None


def _present(cohort: StoredCohort | None) -> StoredCohort:
    if cohort is None:
        raise RuntimeError('sqlite lost the cohort it just wrote')
    return cohort


def _cohort(row: Sequence[object]) -> StoredCohort:
    cohort_id, name, kind, version, created, updated, *current, member_count, origin = row
    return StoredCohort(
        _text(cohort_id),
        _text(name),
        CohortKind(_text(kind)),
        _int(version),
        _text(created),
        _text(updated),
        _version(current),
        _int(member_count) if member_count is not None else None,
        parse_origin(_text(origin)) if origin is not None else None,
    )


def _version(row: Sequence[object]) -> StoredVersion:
    version, wave, predicate, change, from_version, created = row
    return StoredVersion(
        _int(version),
        _int(wave),
        _text(predicate) if predicate is not None else None,
        Change(_text(change)),
        _int(from_version) if from_version is not None else None,
        _text(created),
    )


def _text(value: object) -> str:
    if not isinstance(value, str):
        raise TypeError(f'expected text in the cohort store, got {value!r}')
    return value


def _int(value: object) -> int:
    if not isinstance(value, int):
        raise TypeError(f'expected an integer in the cohort store, got {value!r}')
    return value


def _now() -> str:
    return datetime.now(UTC).isoformat()
