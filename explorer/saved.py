"""Named immutable PID snapshots stored separately from the survey database."""
from dataclasses import dataclass
from datetime import datetime, timezone
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import uuid

from .data import Filters

STORE_PATH = Path(__file__).resolve().parents[1] / 'data/cohorts.sqlite'

@dataclass(frozen=True)
class SavedSummary:
    identifier: str
    name: str
    baseline: Filters
    count: int
    created: str

@dataclass(frozen=True)
class SavedCohort:
    summary: SavedSummary
    members: tuple[int, ...]

class CohortStore:
    def __init__(self, path: Path = STORE_PATH) -> None:
        self.path = path
        path.parent.mkdir(parents=True,exist_ok=True)
        with closing(sqlite3.connect(path)) as connection:
            connection.execute('''CREATE TABLE IF NOT EXISTS cohorts (
                id TEXT PRIMARY KEY,name TEXT NOT NULL COLLATE NOCASE UNIQUE,
                baseline TEXT NOT NULL,members TEXT NOT NULL,member_count INTEGER NOT NULL,created TEXT NOT NULL)''')
            connection.commit()

    def summaries(self) -> tuple[SavedSummary, ...]:
        with closing(sqlite3.connect(self.path)) as connection:
            rows=connection.execute('SELECT id,name,baseline,member_count,created FROM cohorts ORDER BY created DESC,id').fetchall()
        return tuple(SavedSummary(r[0],r[1],Filters.parse(json.loads(r[2])),r[3],r[4]) for r in rows)

    def get(self, identifier: str) -> SavedCohort | None:
        with closing(sqlite3.connect(self.path)) as connection:
            row=connection.execute('SELECT id,name,baseline,member_count,created,members FROM cohorts WHERE id=?',[identifier]).fetchone()
        return SavedCohort(SavedSummary(row[0],row[1],Filters.parse(json.loads(row[2])),row[3],row[4]),tuple(json.loads(row[5]))) if row else None

    def save(self, name: str, baseline: Filters, members: tuple[int, ...]) -> SavedCohort:
        name=name.strip()
        if not name or len(name)>80:
            raise ValueError('Use a cohort name between 1 and 80 characters.')
        summary=SavedSummary(uuid.uuid4().hex,name,baseline,len(set(members)),datetime.now(timezone.utc).isoformat())
        snapshot=tuple(sorted(set(members)))
        try:
            with closing(sqlite3.connect(self.path)) as connection:
                connection.execute('INSERT INTO cohorts VALUES(?,?,?,?,?,?)',
                    [summary.identifier,name,json.dumps(baseline.query()),json.dumps(snapshot),len(snapshot),summary.created])
                connection.commit()
        except sqlite3.IntegrityError as error:
            raise ValueError('That cohort name already exists. Choose a different name.') from error
        return SavedCohort(summary,snapshot)
