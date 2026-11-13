"""Capture golden responses for legacy filter URLs, to prove that predicate-driven filtering returns the same results.

Run from the repository root against the commit whose behaviour is the reference:

    uv run python scripts/capture_legacy_filter_goldens.py

It writes `tests/fixtures/legacy_filter_goldens.json`, which `tests/test_legacy_filter_goldens.py` replays. Long lists
and large CSV files are stored as a digest (see `reduce`), so the fixture stays small while comparisons stay exact.
"""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import duckdb  # noqa: E402

from explorer.app import create_app  # noqa: E402
from explorer.data import DATABASE, Filters, Gender  # noqa: E402

FIXTURE = ROOT / 'tests/fixtures/legacy_filter_goldens.json'
LONGEST_LIST = 200
LONGEST_CSV = 100

# A saved cohort in the store's legacy definition shape: `baseline` is `Filters.query()` as JSON.
SAVED_ID = 'a0' * 16
SAVED_NAME = 'Golden: women aged 20 to 30 in wave 2'
SAVED_CREATED = '2026-11-13T00:00:00+00:00'
SAVED_BASELINE = Filters(wave=2, gender=Gender.FEMALE, age_min=20, age_max=30)

URLS = (
    # Each legacy filter alone.
    '/',
    '/?wave=1',
    '/?wave=2&gender=1',
    '/?wave=3&gender=2',
    '/?wave=4&gender=unknown',
    '/?wave=1&gender=unknown',
    '/?employment=0',
    '/?wave=2&employment=1',
    '/?wave=3&employment=2',
    '/?employment=3',
    '/?wave=2&employment=unemployed',
    '/?wave=3&employment=unknown',
    '/?wave=1&employment=unknown',
    '/?outcome=1',
    '/?wave=2&outcome=2',
    '/?wave=3&outcome=10',
    '/?wave=4&outcome=8',
    '/?wave=1&outcome=missing',
    '/?wave=4&outcome=missing',
    '/?age_min=20',
    '/?age_max=10',
    '/?wave=2&age_min=20&age_max=30',
    '/?age_min=0&age_max=0',
    '/?size_min=5',
    '/?wave=3&size_max=2',
    '/?size_min=3&size_max=4',
    '/?income_min=5000',
    '/?income_max=2000',
    '/?wave=1&income_min=2000&income_max=5000',
    # Combinations.
    '/?wave=1&gender=2&employment=3&age_min=25&age_max=34&size_min=2&size_max=6&income_min=2000&income_max=10000',
    '/?wave=3&gender=1&employment=unemployed&outcome=1&age_min=15&age_max=24',
    '/?gender=unknown&employment=unknown&outcome=missing',
    '/?wave=2&gender=2&income_min=20000',
    # Empty results.
    '/?income_min=0&income_max=0',
    '/?wave=2&outcome=10',
    # Sorts and pages.
    '/?wave=2&gender=2&sort=age',
    '/?wave=2&gender=2&sort=income',
    '/?age_min=50&sort=pid',
    '/?wave=3&employment=3&page=2',
    '/?size_min=4&sort=income&page=2',
    '/?gender=unknown&page=999',
    # Legacy parameter errors.
    '/?age_min=50&age_max=20',
    '/?gender=7',
    # Exports.
    '/export.csv',
    '/export.csv?wave=2&gender=2&age_min=20&age_max=30&sort=age',
    '/export.csv?wave=1&income_max=2000&sort=income',
    '/export.csv?wave=3&outcome=missing',
    # Cohort baselines.
    '/cohort?wave=1&employment=3',
    '/cohort?wave=2&gender=2&age_min=20&age_max=30&follow_wave=1',
    '/cohort?wave=3&employment=unemployed&state=employed&follow_wave=4',
    '/cohort?wave=1&income_min=2000&income_max=5000&page=2',
    '/cohort?wave=4&gender=unknown',
    '/cohort?wave=2&outcome=10',
    '/cohort.csv?wave=1&employment=3',
    '/cohort.csv?wave=2&gender=2&age_min=20&age_max=30',
    '/cohort.csv?wave=3&outcome=missing',
    # An active saved cohort.
    f'/?cohort_id={SAVED_ID}',
    f'/?cohort_id={SAVED_ID}&wave=3&gender=1',
    f'/cohort?cohort_id={SAVED_ID}',
    f'/cohort?cohort_id={SAVED_ID}&follow_wave=4&state=employed',
    f'/cohort.csv?cohort_id={SAVED_ID}',
    f'/export.csv?cohort_id={SAVED_ID}&wave=4',
    f'/session?cohort_id={SAVED_ID}',
    '/saved-cohorts?wave=2&gender=1',
)

# Saving a cohort from legacy form fields; the stored member snapshot is compared.
SAVES = (
    {'name': 'Saved from legacy fields', 'wave': '3', 'employment': 'unemployed', 'age_min': '15', 'age_max': '24'},
    {'name': 'Saved inside the active cohort', 'wave': '3', 'gender': '2', 'cohort_id': SAVED_ID},
)


def digest(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def reduce(value: object) -> object:
    """Replace each list longer than `LONGEST_LIST` by its length and digest, recursively."""
    if isinstance(value, list):
        if len(value) > LONGEST_LIST:
            return {'list_sha256': digest(json.dumps(value, sort_keys=True)), 'length': len(value)}
        return [reduce(item) for item in value]
    if isinstance(value, dict):
        return {key: reduce(item) for key, item in value.items()}
    return value


def reduce_csv(text: str) -> object:
    lines = text.splitlines()
    if len(lines) <= LONGEST_CSV:
        return text
    return {'csv_sha256': digest(text), 'lines': len(lines), 'head': lines[:5]}


def create_store(path: Path, members: list[int]) -> None:
    """A cohort store holding the golden saved cohort, written the way `CohortStore.save` wrote it."""
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(
            """CREATE TABLE IF NOT EXISTS cohorts (
            id TEXT PRIMARY KEY,name TEXT NOT NULL COLLATE NOCASE UNIQUE,
            baseline TEXT NOT NULL,members TEXT NOT NULL,member_count INTEGER NOT NULL,created TEXT NOT NULL)"""
        )
        connection.execute(
            'INSERT INTO cohorts VALUES(?,?,?,?,?,?)',
            [
                SAVED_ID,
                SAVED_NAME,
                json.dumps(SAVED_BASELINE.query()),
                json.dumps(members),
                len(members),
                SAVED_CREATED,
            ],
        )
        connection.commit()


def stored_members(path: Path, name: str) -> list[int]:
    """The members of the snapshot cohort called `name`; none if the save was refused."""
    with closing(sqlite3.connect(path)) as connection:
        row = connection.execute(
            'SELECT s.members FROM cohort c JOIN cohort_snapshot s ON s.cohort_id = c.id WHERE c.name = ?', [name]
        ).fetchone()
    members: list[int] = json.loads(row[0]) if row else []
    return members


def capture(store: Path, saved: Mapping[str, object]) -> dict[str, object]:
    app = create_app(store)
    app.testing = True
    responses: dict[str, object] = {}
    for url in URLS:
        # A fresh client per request, so a cohort cookie set by one URL never leaks into the next.
        response = app.test_client().get(url, headers={'Accept': 'application/json'})
        body: object
        if response.mimetype == 'text/csv':
            body = reduce_csv(response.get_data(as_text=True))
        else:
            body = reduce(response.get_json())
        responses[url] = {'status': response.status_code, 'mimetype': response.mimetype, 'body': body}
    saves: list[dict[str, object]] = []
    for form in SAVES:
        fields = {key: value for key, value in form.items() if key != 'cohort_id'}
        query = f'?cohort_id={form["cohort_id"]}' if 'cohort_id' in form else ''
        response = app.test_client().post(f'/saved-cohorts{query}', data=fields)
        members = stored_members(store, str(form['name']))
        saves.append(
            {
                'form': dict(form),
                'status': response.status_code,
                'count': len(members),
                'members_sha256': digest(json.dumps(members)),
            }
        )
    return {'saved_cohort': saved, 'responses': responses, 'saves': saves}


def main() -> None:
    # Any fixed member list will do; these are the people the saved baseline selected when it was captured.
    with closing(duckdb.connect(str(DATABASE), read_only=True)) as connection:
        rows = connection.execute(
            'SELECT pid FROM person_wave WHERE wave=2 AND best_gen=2 AND best_age_yrs BETWEEN 20 AND 30 ORDER BY pid'
        ).fetchall()
    members = [int(row[0]) for row in rows]
    saved = {
        'id': SAVED_ID,
        'name': SAVED_NAME,
        'created': SAVED_CREATED,
        'baseline': SAVED_BASELINE.query(),
        'members': members,
    }
    with tempfile.TemporaryDirectory() as directory:
        store = Path(directory) / 'cohorts.sqlite'
        create_store(store, members)
        golden = capture(store, saved)
    FIXTURE.write_text(json.dumps(golden, indent=1, sort_keys=True, ensure_ascii=False) + '\n')
    print(f'wrote {len(URLS)} responses and {len(SAVES)} saves to {FIXTURE.relative_to(ROOT)}')


if __name__ == '__main__':
    main()
