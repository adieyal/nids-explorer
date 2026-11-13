"""The cohort tables of the sqlite user store (`PRAGMA user_version` 1), and the one-off migration from the legacy
`cohorts` table of frozen person IDs."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from contextlib import closing
import json
from pathlib import Path
import shutil
import sqlite3

from explorer.modules.cohorts import (
    Change,
    CohortKind,
    SetOperation,
    StoredFromDefinition,
    StoredFromSetOperation,
    StoredOrigin,
    VersionRef,
)
from explorer.modules.rules import RulesFacade

SCHEMA_VERSION = 1
TABLES = (
    """CREATE TABLE cohort (
    id       TEXT PRIMARY KEY,
    name     TEXT NOT NULL COLLATE NOCASE UNIQUE,
    kind     TEXT NOT NULL CHECK (kind IN ('dynamic', 'snapshot')),
    entity   TEXT NOT NULL DEFAULT 'person' CHECK (entity = 'person'),
    version  INTEGER NOT NULL,
    created  TEXT NOT NULL,
    updated  TEXT NOT NULL)""",
    """CREATE TABLE cohort_version (
    cohort_id    TEXT NOT NULL REFERENCES cohort(id) ON DELETE CASCADE,
    version      INTEGER NOT NULL,
    wave         INTEGER NOT NULL CHECK (wave BETWEEN 1 AND 4),
    predicate    TEXT,
    change       TEXT NOT NULL CHECK (change IN ('created', 'edited', 'restored', 'imported')),
    from_version INTEGER,
    created      TEXT NOT NULL,
    PRIMARY KEY (cohort_id, version))""",
    """CREATE TABLE cohort_snapshot (
    cohort_id    TEXT PRIMARY KEY REFERENCES cohort(id) ON DELETE CASCADE,
    members      TEXT NOT NULL,
    member_count INTEGER NOT NULL,
    origin       TEXT NOT NULL)""",
)
LEGACY_TABLE = 'cohorts'
KEPT_LEGACY_TABLE = 'cohorts_v0'

type LegacyFilters = Callable[[Mapping[str, str]], tuple[int, tuple[str, ...]]]
"""Legacy filter parameters (`Filters.query()`) as their wave and canonical `f=` texts."""


class StoreMigrationError(Exception):
    """The user store could not be brought to the current schema; nothing was changed."""


def backup_path(path: Path) -> Path:
    return path.with_name(f'{path.name}.pre-v1')


def migrate(path: Path, legacy_filters: LegacyFilters, rules: RulesFacade) -> None:
    """Brings the store at `path` to schema version 1, in one transaction; a no-op once done.

    Legacy cohorts become snapshots with the same ids, names, members and creation times. The legacy table is renamed
    to `cohorts_v0` and kept, and the file is first copied to `<name>.pre-v1` (never overwritten). Raises
    `StoreMigrationError` naming the legacy row that failed, after rolling everything back.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(path, isolation_level=None)) as connection:
        if _user_version(connection) == SCHEMA_VERSION:
            return
        row_id: str | None = None
        connection.execute('BEGIN IMMEDIATE')
        try:
            version = _user_version(connection)
            if version == SCHEMA_VERSION:
                connection.execute('ROLLBACK')
                return
            if version > SCHEMA_VERSION:
                raise StoreMigrationError(
                    f'The user store {path} has schema version {version}, newer than this app ({SCHEMA_VERSION}).'
                )
            legacy = _legacy_rows(connection)
            if legacy and not backup_path(path).exists():
                # The write lock is held and nothing is written yet, so the file on disk is consistent.
                shutil.copy2(path, backup_path(path))
            for statement in TABLES:
                connection.execute(statement)
            for row in legacy or ():
                row_id = str(row[0])
                _import(connection, row, legacy_filters, rules)
            row_id = None
            if legacy is not None:
                connection.execute(f'ALTER TABLE {LEGACY_TABLE} RENAME TO {KEPT_LEGACY_TABLE}')
            connection.execute(f'PRAGMA user_version = {SCHEMA_VERSION}')
            connection.execute('COMMIT')
        except Exception as error:
            connection.execute('ROLLBACK')
            if isinstance(error, StoreMigrationError):
                raise
            where = f' at legacy cohort {row_id!r}' if row_id is not None else ''
            raise StoreMigrationError(f'Could not migrate the user store {path}{where}: {error}') from error


def origin_json(origin: StoredOrigin) -> str:
    """The origin as stored: predicate documents are embedded as JSON, never interpreted."""
    match origin:
        case StoredFromDefinition(wave, predicate, source):
            value: dict[str, object] = {
                'kind': 'definition',
                'wave': wave,
                'predicate': json.loads(predicate) if predicate is not None else None,
                'source': _ref_json(source) if source is not None else None,
            }
        case StoredFromSetOperation(operation, operands):
            value = {'kind': 'set', 'operation': str(operation), 'operands': [_ref_json(ref) for ref in operands]}
    return json.dumps(value, separators=(',', ':'))


def parse_origin(text: str) -> StoredOrigin:
    value: object = json.loads(text)
    if not isinstance(value, dict):
        raise TypeError(f'unexpected cohort origin {text!r}')
    if value.get('kind') == 'definition':
        wave, predicate, source = value.get('wave'), value.get('predicate'), value.get('source')
        if not isinstance(wave, int):
            raise TypeError(f'unexpected cohort origin {text!r}')
        document = json.dumps(predicate, separators=(',', ':')) if predicate is not None else None
        return StoredFromDefinition(wave, document, _parse_ref(source) if source is not None else None)
    operands = value.get('operands')
    if value.get('kind') != 'set' or not isinstance(operands, list) or len(operands) != 2:
        raise TypeError(f'unexpected cohort origin {text!r}')
    return StoredFromSetOperation(
        SetOperation(str(value.get('operation'))), (_parse_ref(operands[0]), _parse_ref(operands[1]))
    )


def _import(
    connection: sqlite3.Connection, row: tuple[object, ...], legacy_filters: LegacyFilters, rules: RulesFacade
) -> None:
    cohort_id, name, baseline, members, created = row
    if not isinstance(baseline, str) or not isinstance(members, str):
        raise TypeError('the definition or members are not text')
    wave, texts = _definition(baseline, legacy_filters)
    predicate = rules.parse_filters(texts)
    document = rules.to_document(predicate) if predicate is not None else None
    people: object = json.loads(members)
    if not isinstance(people, list):
        raise TypeError('the members are not a list')
    snapshot = sorted({int(pid) for pid in people})
    connection.execute(
        'INSERT INTO cohort (id, name, kind, version, created, updated) VALUES (?, ?, ?, 1, ?, ?)',
        [cohort_id, name, str(CohortKind.SNAPSHOT), created, created],
    )
    connection.execute(
        'INSERT INTO cohort_version (cohort_id, version, wave, predicate, change, from_version, created) '
        'VALUES (?, 1, ?, NULL, ?, NULL, ?)',
        [cohort_id, wave, str(Change.IMPORTED), created],
    )
    connection.execute(
        'INSERT INTO cohort_snapshot (cohort_id, members, member_count, origin) VALUES (?, ?, ?, ?)',
        [cohort_id, json.dumps(snapshot), len(snapshot), origin_json(StoredFromDefinition(wave, document, None))],
    )


def _definition(baseline: str, legacy_filters: LegacyFilters) -> tuple[int, tuple[str, ...]]:
    """A legacy row's wave and `f=` texts: `{"wave": w, "filters": [...]}` as is, older legacy filter parameters
    translated."""
    fields: object = json.loads(baseline)
    if not isinstance(fields, dict):
        raise TypeError('the definition is not an object')
    filters = fields.get('filters')
    if isinstance(filters, list):
        return int(fields['wave']), tuple(str(text) for text in filters)
    return legacy_filters({str(key): str(value) for key, value in fields.items()})


def _legacy_rows(connection: sqlite3.Connection) -> list[tuple[object, ...]] | None:
    """The legacy table's rows, or None if there is no legacy table."""
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", [LEGACY_TABLE]
    ).fetchone()
    if exists is None:
        return None
    rows = connection.execute(f'SELECT id, name, baseline, members, created FROM {LEGACY_TABLE} ORDER BY created, id')
    return [tuple(row) for row in rows.fetchall()]


def _user_version(connection: sqlite3.Connection) -> int:
    row = connection.execute('PRAGMA user_version').fetchone()
    return int(row[0])


def _ref_json(ref: VersionRef) -> dict[str, object]:
    return {'id': ref.id, 'name': ref.name, 'version': ref.version}


def _parse_ref(value: object) -> VersionRef:
    if not isinstance(value, dict):
        raise TypeError(f'unexpected cohort reference {value!r}')
    identifier, name, version = value.get('id'), value.get('name'), value.get('version')
    if not isinstance(identifier, str) or not isinstance(name, str) or not isinstance(version, int):
        raise TypeError(f'unexpected cohort reference {value!r}')
    return VersionRef(identifier, name, version)
