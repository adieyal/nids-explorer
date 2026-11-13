"""Capture person-page domain cards as a golden fixture for the concept-layer regression test.

Requests every built-in domain, in every wave, for a deterministic sample of people through the JSON API, and
records the cards exactly as the frontend receives them, plus the indicator and domain metadata. The sample covers
adults, children, proxies, roster-only people (single and ambiguous roster associations, with and without an
explicit roster choice), missing and out-of-range values, and people viewed with an active saved cohort.

    uv run python -m scripts.capture_domain_cards_golden [output]
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import uuid

import duckdb

from explorer.app import create_app
from explorer.data import DATABASE

OUTPUT = Path(__file__).resolve().parents[1] / 'tests/fixtures/domain_cards_golden.json'
DOMAINS = ('education', 'family', 'work', 'finances', 'health', 'housing')
COHORT_NAME = 'Golden sample'
JSON = {'Accept': 'application/json'}


def saved_cohort(path: Path, name: str, members: list[int]) -> str:
    """Writes a wave-4 saved cohort of `members` as a legacy `cohorts` row, which `create_app` migrates to a snapshot;
    returns its id."""
    identifier = uuid.uuid4().hex
    with closing(sqlite3.connect(path)) as connection:
        connection.execute(
            'CREATE TABLE cohorts (id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, '
            'baseline TEXT NOT NULL, members TEXT NOT NULL, member_count INTEGER NOT NULL, created TEXT NOT NULL)'
        )
        connection.execute(
            'INSERT INTO cohorts VALUES (?, ?, ?, ?, ?, ?)',
            [identifier, name, json.dumps({'wave': 4, 'filters': []}), json.dumps(members), len(members), '2026-01-01'],
        )
        connection.commit()
    return identifier


# Each query yields PIDs in a fixed order; `take` keeps the first n distinct, unseen ones.
SAMPLES: tuple[tuple[str, str, int], ...] = (
    ('known test people', 'SELECT unnest([314585, 760135, 720561]) AS pid', 3),
    ('adults in all four waves', 'SELECT pid FROM adult GROUP BY pid HAVING count(*) = 4 ORDER BY pid % 7919, pid', 5),
    ('children', 'SELECT DISTINCT pid FROM child ORDER BY pid % 7907, pid', 4),
    ('child who becomes an adult', 'SELECT pid FROM child JOIN adult USING (pid) ORDER BY pid % 7901, pid', 2),
    ('proxy respondents', 'SELECT DISTINCT pid FROM proxy ORDER BY pid % 7883, pid', 2),
    (
        'roster-only, single roster association',
        """SELECT m.pid FROM membership_profile m JOIN person_profile p USING (wave, pid)
           WHERE p.hhid IS NULL GROUP BY m.wave, m.pid HAVING count(*) = 1 ORDER BY m.pid % 7877, m.pid""",
        4,
    ),
    (
        'roster-only, ambiguous roster associations',
        """SELECT m.pid FROM membership_profile m JOIN person_profile p USING (wave, pid)
           WHERE p.hhid IS NULL GROUP BY m.wave, m.pid HAVING count(*) > 1 ORDER BY m.pid""",
        4,
    ),
    ('no recorded pay', 'SELECT pid FROM individual_derived WHERE wave = 4 AND fwag IS NULL ORDER BY pid', 1),
    ('missing marital status', 'SELECT DISTINCT pid FROM adult WHERE a_marstt IN (-9, -8, -3) ORDER BY pid', 2),
    ('unknown education', 'SELECT DISTINCT pid FROM individual_derived WHERE best_edu = -9 ORDER BY pid', 1),
    ('unknown employment', 'SELECT DISTINCT pid FROM individual_derived WHERE empl_stat = -8 ORDER BY pid', 1),
    (
        'null wave-4 marital status',
        'SELECT pid FROM individual_derived WHERE wave = 4 AND best_marstt IS NULL ORDER BY pid',
        1,
    ),
    ('missing work hours code', 'SELECT DISTINCT pid FROM adult WHERE a_em1hrs IN (-9, -8, -3) ORDER BY pid', 1),
    ('negative net worth', 'SELECT pid FROM individual_derived WHERE pi_net_worth_i < 0 ORDER BY pid', 2),
    ('blood pressure not asked', 'SELECT DISTINCT pid FROM adult WHERE a_bpsys_1 = -2 ORDER BY pid', 1),
    ('life satisfaction not applicable', 'SELECT DISTINCT pid FROM adult WHERE a_wbsat = -5 ORDER BY pid', 1),
    (
        'missing household income',
        """SELECT DISTINCT p.pid FROM person_profile p JOIN household_derived h USING (wave, hhid)
           WHERE h.hhincome IS NULL OR h.hhincome < 0 ORDER BY p.pid""",
        2,
    ),
    (
        'missing water source',
        """SELECT DISTINCT p.pid FROM person_profile p JOIN household_questionnaire h USING (wave, hhid)
           WHERE h.h_watsrc < 0 ORDER BY p.pid""",
        1,
    ),
    ('people missing whole waves', 'SELECT pid FROM persons ORDER BY waves_with_evidence, pid % 7873, pid', 3),
)
COHORT_VIEWERS = 4  # sampled people, from the start of the sample, also viewed with the saved cohort active
COHORT_OUTSIDER = 'SELECT pid FROM persons WHERE pid % 97 <> 0 ORDER BY pid % 7867, pid'


def take(connection: duckdb.DuckDBPyConnection, sql: str, count: int, seen: set[int]) -> list[int]:
    chosen: list[int] = []
    for (pid,) in connection.execute(sql).fetchall():
        if len(chosen) == count:
            break
        if int(pid) not in seen:
            chosen.append(int(pid))
            seen.add(int(pid))
    if len(chosen) < count:
        raise SystemExit(f'Only {len(chosen)} people for {sql!r}')
    return chosen


def roster_choices(connection: duckdb.DuckDBPyConnection, pid: int) -> list[tuple[int, int]]:
    """`(wave, hhid)` roster associations of a person without a link-file household, where there are several."""
    rows = connection.execute(
        """SELECT m.wave, m.hhid FROM membership_profile m JOIN person_profile p USING (wave, pid)
           WHERE m.pid = ? AND p.hhid IS NULL
             AND (SELECT count(*) FROM membership_profile o WHERE o.wave = m.wave AND o.pid = m.pid) > 1
           ORDER BY m.wave, m.hhid""",
        [pid],
    ).fetchall()
    return [(int(wave), int(hhid)) for wave, hhid in rows]


def cases(connection: duckdb.DuckDBPyConnection) -> Iterator[dict[str, object]]:
    seen: set[int] = set()
    sample: list[tuple[str, int]] = []
    for label, sql, count in SAMPLES:
        sample.extend((label, pid) for pid in take(connection, sql, count, seen))
    for label, pid in sample:
        choices = roster_choices(connection, pid)
        for wave in range(1, 5):
            for domain in DOMAINS:
                yield {'sample': label, 'pid': pid, 'wave': wave, 'domain': domain, 'params': {}, 'cohort': False}
            for choice_wave, hhid in choices:
                if choice_wave == wave:
                    for domain in DOMAINS:
                        yield {
                            'sample': f'{label}, explicit roster choice',
                            'pid': pid,
                            'wave': wave,
                            'domain': domain,
                            'params': {'roster_hhid': str(hhid)},
                            'cohort': False,
                        }
    viewers = [(label, pid) for label, pid in sample[:COHORT_VIEWERS]]
    viewers.extend(('outside the saved cohort', pid) for pid in take(connection, COHORT_OUTSIDER, 1, seen))
    for label, pid in viewers:
        for wave in range(1, 5):
            for domain in DOMAINS:
                yield {
                    'sample': f'{label}, saved cohort active',
                    'pid': pid,
                    'wave': wave,
                    'domain': domain,
                    'params': {},
                    'cohort': True,
                }


def cohort_members(connection: duckdb.DuckDBPyConnection) -> list[int]:
    """People whose PID is a multiple of 97; small enough for category ties and sparse groups."""
    rows = connection.execute('SELECT pid FROM persons WHERE pid % 97 = 0 ORDER BY pid').fetchall()
    return [int(pid) for (pid,) in rows]


def request_path(case: dict[str, object], cohort_id: str) -> str:
    params = {'wave': str(case['wave']), 'domain': str(case['domain'])}
    raw = case['params']
    if isinstance(raw, dict):
        params.update({str(key): str(value) for key, value in raw.items()})
    if case['cohort']:
        params['cohort_id'] = cohort_id
    return f'/people/{case["pid"]}?' + '&'.join(f'{key}={value}' for key, value in params.items())


def main() -> None:
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else OUTPUT
    with duckdb.connect(str(DATABASE), read_only=True) as connection:
        planned = list(cases(connection))
        members = cohort_members(connection)
    insiders = {int(str(case['pid'])) for case in planned if case['cohort'] and 'outside' not in str(case['sample'])}
    members = sorted(set(members) | insiders)
    with tempfile.TemporaryDirectory() as directory:
        store_path = Path(directory) / 'cohorts.sqlite'
        cohort_id = saved_cohort(store_path, COHORT_NAME, members)
        app = create_app(store_path)
        client = app.test_client()
        manifest = client.get('/metadata').get_json()
        metadata = client.get(manifest['url']).get_json()
        recorded: list[dict[str, object]] = []
        for case in planned:
            response = client.get(request_path(case, cohort_id), headers=JSON)
            if response.status_code != 200:
                raise SystemExit(f'{request_path(case, "<cohort>")} returned {response.status_code}')
            data = response.get_json()['data']
            recorded.append(
                case
                | {
                    'context_hhid': data['context_hhid'],
                    'context_source': data['context_source'],
                    'indicator_cards': data['indicator_cards'],
                }
            )
    document = {
        'cohort': {'name': COHORT_NAME, 'members': members},
        'metadata': {'indicators': metadata['indicators'], 'domains': metadata['domains']},
        'cases': recorded,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(case, sort_keys=True, ensure_ascii=False) for case in recorded]
    head = json.dumps({key: document[key] for key in ('cohort', 'metadata')}, sort_keys=True, ensure_ascii=False)
    output.write_text(head[:-1] + ',\n"cases": [\n' + ',\n'.join(lines) + '\n]}\n', encoding='utf-8')
    print(f'{len(recorded)} cases, {len({case["pid"] for case in recorded})} people -> {output}')


if __name__ == '__main__':
    main()
