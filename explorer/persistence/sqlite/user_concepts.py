"""Keeps user concepts in tables of the sqlite user store (the file that also holds saved cohorts and views)."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from pathlib import Path
import sqlite3

from explorer.modules.concepts import ConceptConflict, NewConcept, StoredConcept

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS user_concept (
    key TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    unit TEXT,
    note TEXT NOT NULL DEFAULT '',
    definition TEXT NOT NULL,
    created TEXT NOT NULL,
    updated TEXT NOT NULL)""",
    'CREATE TABLE IF NOT EXISTS user_concept_revision (revision INTEGER NOT NULL)',
    'INSERT INTO user_concept_revision (revision) SELECT 0 WHERE NOT EXISTS (SELECT 1 FROM user_concept_revision)',
)
SELECT = 'SELECT key, title, unit, note, definition, created, updated FROM user_concept'
BUMP = 'UPDATE user_concept_revision SET revision = revision + 1'


class SqliteUserConceptStore:
    """The revision is one row, bumped in the transaction of every write that changes a concept; the cohort schema's
    `user_version` is untouched."""

    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            for statement in SCHEMA:
                connection.execute(statement)

    def all(self) -> tuple[StoredConcept, ...]:
        with self._connect() as connection:
            rows = connection.execute(f'{SELECT} ORDER BY key').fetchall()
        return tuple(_concept(row) for row in rows)

    def get(self, key: str) -> StoredConcept | None:
        with self._connect() as connection:
            row = connection.execute(f'{SELECT} WHERE key = ?', [key]).fetchone()
        return _concept(row) if row is not None else None

    def add(self, concept: NewConcept) -> StoredConcept:
        now = _now()
        try:
            with self._connect() as connection:
                connection.execute(
                    'INSERT INTO user_concept (key, title, unit, note, definition, created, updated) '
                    'VALUES (?, ?, ?, ?, ?, ?, ?)',
                    [concept.key, concept.title, concept.unit, concept.note, concept.definition, now, now],
                )
                connection.execute(BUMP)
        except sqlite3.IntegrityError as error:
            raise ConceptConflict(concept.key) from error
        return StoredConcept(concept.key, concept.title, concept.unit, concept.note, concept.definition, now, now)

    def replace(self, key: str, concept: NewConcept) -> StoredConcept | None:
        """Changes everything but the key and the creation time; `concept.key` must be `key`."""
        if concept.key != key:
            raise ValueError(f'a user concept key is immutable: {key!r} cannot become {concept.key!r}')
        with self._connect() as connection:
            cursor = connection.execute(
                'UPDATE user_concept SET title = ?, unit = ?, note = ?, definition = ?, updated = ? WHERE key = ?',
                [concept.title, concept.unit, concept.note, concept.definition, _now(), key],
            )
            if cursor.rowcount != 1:
                return None
            connection.execute(BUMP)
            row = connection.execute(f'{SELECT} WHERE key = ?', [key]).fetchone()
        return _concept(row) if row is not None else None

    def remove(self, key: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute('DELETE FROM user_concept WHERE key = ?', [key])
            if cursor.rowcount != 1:
                return False
            connection.execute(BUMP)
        return True

    def revision(self) -> int:
        with self._connect() as connection:
            row = connection.execute('SELECT revision FROM user_concept_revision').fetchone()
        if row is None or not isinstance(row[0], int):
            raise TypeError(f'unexpected user_concept_revision row {row!r}')
        return row[0]

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """A connection committing on success and rolling back on an error."""
        with closing(sqlite3.connect(self._path)) as connection, connection:
            yield connection


def _concept(row: Sequence[object]) -> StoredConcept:
    key, title, unit, note, definition, created, updated = row
    if not all(isinstance(value, str) for value in (key, title, note, definition, created, updated)):
        raise TypeError(f'unexpected user_concept row {row!r}')
    if unit is not None and not isinstance(unit, str):
        raise TypeError(f'unexpected user_concept row {row!r}')
    return StoredConcept(str(key), str(title), unit, str(note), str(definition), str(created), str(updated))


def _now() -> str:
    return datetime.now(UTC).isoformat()
