"""Keeps user domains in a table of the sqlite user store (the file that also holds saved cohorts)."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3

from explorer.modules.domains import Domain, DomainConflict, UserDomain

SCHEMA = """CREATE TABLE IF NOT EXISTS domains (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    concepts TEXT NOT NULL,
    based_on TEXT)"""


class SqliteDomainStore:
    """`concepts` is stored as a JSON list of keys. AUTOINCREMENT keeps a deleted domain's id from being reused."""

    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(SCHEMA)

    def all(self) -> tuple[UserDomain, ...]:
        with self._connect() as connection:
            rows = connection.execute('SELECT id, name, concepts, based_on FROM domains ORDER BY id').fetchall()
        return tuple(_domain(row) for row in rows)

    def get(self, number: int) -> UserDomain | None:
        with self._connect() as connection:
            row = connection.execute(
                'SELECT id, name, concepts, based_on FROM domains WHERE id = ?', [number]
            ).fetchone()
        return _domain(row) if row is not None else None

    def add(self, name: str, concepts: tuple[str, ...], based_on: Domain | None) -> UserDomain:
        with self._connect() as connection:
            cursor = connection.execute(
                'INSERT INTO domains (name, concepts, based_on) VALUES (?, ?, ?)',
                [name, json.dumps(list(concepts)), based_on],
            )
            number = cursor.lastrowid
        if number is None:
            raise RuntimeError('sqlite did not report the new domain id')
        return UserDomain(number, name, concepts, based_on)

    def replace(self, domain: UserDomain) -> bool:
        with self._connect() as connection:
            cursor = connection.execute(
                'UPDATE domains SET name = ?, concepts = ?, based_on = ? WHERE id = ?',
                [domain.name, json.dumps(list(domain.concepts)), domain.based_on, domain.number],
            )
        return cursor.rowcount == 1

    def remove(self, number: int) -> bool:
        with self._connect() as connection:
            cursor = connection.execute('DELETE FROM domains WHERE id = ?', [number])
        return cursor.rowcount == 1

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """A connection committing on success; a duplicate name raises `DomainConflict`."""
        with closing(sqlite3.connect(self._path)) as connection:
            try:
                with connection:
                    yield connection
            except sqlite3.IntegrityError as error:
                raise DomainConflict('A domain with that name already exists. Choose a different name.') from error


def _domain(row: Sequence[object]) -> UserDomain:
    number, name, concepts, based_on = row
    if not isinstance(number, int) or not isinstance(name, str) or not isinstance(concepts, str):
        raise TypeError(f'unexpected domains row {row!r}')
    keys: object = json.loads(concepts)
    if not isinstance(keys, list):
        raise TypeError(f'domain {number} concepts are not a list')
    return UserDomain(number, name, tuple(str(key) for key in keys), Domain(str(based_on)) if based_on else None)
