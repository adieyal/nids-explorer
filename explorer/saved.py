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
    """`filters` are the canonical `f=` filters that selected `members` at the baseline's wave."""
    summary: SavedSummary
    members: tuple[int, ...]
    filters: tuple[str, ...]

def definition(stored: str) -> tuple[Filters, tuple[str, ...]]:
    """A stored definition as legacy filters and `f=` filters.

    Definitions are `{"wave": w, "filters": [...]}`. Older ones are legacy filter parameters (`Filters.query()`);
    they are translated when read and never rewritten. A current definition's legacy filters hold only its wave.
    """
    fields=json.loads(stored)
    if isinstance(fields.get('filters'),list):
        return Filters.parse({'wave':str(fields['wave'])}),tuple(str(text) for text in fields['filters'])
    baseline=Filters.parse(fields)
    return baseline,baseline.predicate_filters()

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
        return tuple(SavedSummary(r[0],r[1],definition(r[2])[0],r[3],r[4]) for r in rows)

    def get(self, identifier: str) -> SavedCohort | None:
        with closing(sqlite3.connect(self.path)) as connection:
            row=connection.execute('SELECT id,name,baseline,member_count,created,members FROM cohorts WHERE id=?',[identifier]).fetchone()
        if row is None:
            return None
        baseline,filters=definition(row[2])
        return SavedCohort(SavedSummary(row[0],row[1],baseline,row[3],row[4]),tuple(json.loads(row[5])),filters)

    def save(self, name: str, wave: int, filters: tuple[str, ...], members: tuple[int, ...]) -> SavedCohort:
        """Save `members` with their definition: the canonical `f=` filters that selected them at `wave`."""
        name=name.strip()
        if not name or len(name)>80:
            raise ValueError('Use a cohort name between 1 and 80 characters.')
        stored=json.dumps({'wave':wave,'filters':list(filters)})
        summary=SavedSummary(uuid.uuid4().hex,name,definition(stored)[0],len(set(members)),datetime.now(timezone.utc).isoformat())
        snapshot=tuple(sorted(set(members)))
        try:
            with closing(sqlite3.connect(self.path)) as connection:
                connection.execute('INSERT INTO cohorts VALUES(?,?,?,?,?,?)',
                    [summary.identifier,name,stored,json.dumps(snapshot),len(snapshot),summary.created])
                connection.commit()
        except sqlite3.IntegrityError as error:
            raise ValueError('That cohort name already exists. Choose a different name.') from error
        return SavedCohort(summary,snapshot,filters)
