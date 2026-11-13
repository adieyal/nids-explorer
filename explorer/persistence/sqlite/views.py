"""Keeps saved views in a table of the sqlite user store."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from contextlib import closing, contextmanager
from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
import uuid

from explorer.modules.views import Param, StoredView, ViewConflict, ViewPage

SCHEMA = """CREATE TABLE IF NOT EXISTS saved_view (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL COLLATE NOCASE UNIQUE,
    page TEXT NOT NULL,
    params TEXT NOT NULL,
    created TEXT NOT NULL,
    updated TEXT NOT NULL)"""
SELECT = 'SELECT id, name, page, params, created, updated FROM saved_view'


class SqliteViewStore:
    """`params` is stored as a JSON list of `[key, value]` pairs, in order."""

    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as connection:
            connection.execute(SCHEMA)

    def all(self, page: ViewPage | None) -> tuple[StoredView, ...]:
        with self._connect() as connection:
            if page is None:
                rows = connection.execute(f'{SELECT} ORDER BY updated DESC, id').fetchall()
            else:
                rows = connection.execute(f'{SELECT} WHERE page = ? ORDER BY updated DESC, id', [page]).fetchall()
        return tuple(_view(row) for row in rows)

    def get(self, view_id: str) -> StoredView | None:
        with self._connect() as connection:
            row = connection.execute(f'{SELECT} WHERE id = ?', [view_id]).fetchone()
        return _view(row) if row is not None else None

    def add(self, name: str, page: ViewPage, params: tuple[Param, ...]) -> StoredView:
        now = _now()
        view = StoredView(uuid.uuid4().hex, name, page, params, now, now)
        with self._connect() as connection:
            connection.execute(
                'INSERT INTO saved_view (id, name, page, params, created, updated) VALUES (?, ?, ?, ?, ?, ?)',
                [view.id, name, str(page), _params_json(params), view.created, view.updated],
            )
        return view

    def replace(self, view_id: str, name: str, params: tuple[Param, ...]) -> StoredView | None:
        with self._connect() as connection:
            cursor = connection.execute(
                'UPDATE saved_view SET name = ?, params = ?, updated = ? WHERE id = ?',
                [name, _params_json(params), _now(), view_id],
            )
            row = connection.execute(f'{SELECT} WHERE id = ?', [view_id]).fetchone()
        return _view(row) if cursor.rowcount == 1 and row is not None else None

    def remove(self, view_id: str) -> bool:
        with self._connect() as connection:
            cursor = connection.execute('DELETE FROM saved_view WHERE id = ?', [view_id])
        return cursor.rowcount == 1

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """A connection committing on success; a duplicate name raises `ViewConflict`."""
        with closing(sqlite3.connect(self._path)) as connection:
            try:
                with connection:
                    yield connection
            except sqlite3.IntegrityError as error:
                raise ViewConflict('A view with that name already exists. Choose a different name.') from error


def _params_json(params: tuple[Param, ...]) -> str:
    return json.dumps([[key, value] for key, value in params])


def _view(row: Sequence[object]) -> StoredView:
    view_id, name, page, params, created, updated = row
    if not all(isinstance(value, str) for value in row):
        raise TypeError(f'unexpected saved_view row {row!r}')
    pairs: object = json.loads(str(params))
    if not isinstance(pairs, list):
        raise TypeError(f'view {view_id} params are not a list')
    return StoredView(
        str(view_id), str(name), ViewPage(str(page)), tuple(_param(pair) for pair in pairs), str(created), str(updated)
    )


def _param(pair: object) -> Param:
    if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(part, str) for part in pair):
        raise TypeError(f'unexpected view parameter {pair!r}')
    return str(pair[0]), str(pair[1])


def _now() -> str:
    return datetime.now(UTC).isoformat()
