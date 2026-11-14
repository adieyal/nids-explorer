"""Capture the household family payloads as a golden fixture for the kinship regression test (phase6.md §7.2).

Requests the filmstrip, household page and person household-story routes through the JSON API for households that
exercise every degraded path of the family graph (self-links, conflicting parent IDs, no unique head, a household
with no residents, a split, a person with several roster associations), with residents only and everyone listed.
Filmstrips are recorded as the raw response body; for the pages, which carry much more than the family, the family
keys are recorded as compact JSON in response order. Each payload is stored as its byte length and SHA-256.

    uv run python -m scripts.capture_family_payloads_golden [output]
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile

from explorer.app import create_app

OUTPUT = Path(__file__).resolve().parents[1] / 'tests/fixtures/family_payloads_golden.json'
JSON = {'Accept': 'application/json'}

HOUSEHOLDS: tuple[tuple[int, int, str], ...] = (
    (1, 101028, 'cohabiting partners'),
    (1, 101655, 'conflicting mother IDs'),
    (1, 106118, 'self-link'),
    (1, 101065, 'no head recorded'),
    (2, 212171, 'two heads recorded'),
    (1, 101857, 'split into six households'),
    (3, 302787, 'wave 3'),
    (4, 401818, 'married parents and a grandchild'),
    (4, 407986, 'roster codes and head roles'),
    (4, 414063, 'no residents'),
)
PEOPLE: tuple[tuple[int, int, str], ...] = (
    (316891, 1, 'several roster associations in one wave'),
    (314585, 2, 'household story across all waves'),
    (321815, 1, 'recorded as their own relative'),
)
PAGE_KEYS = {
    'household': ('family', 'family_tables', 'layout'),
    'person_households': ('snapshots', 'family_tables', 'layouts'),
}


def requests() -> list[tuple[str, str]]:
    """(url, kind) in a fixed order: kind is 'raw' or a page name."""
    found: list[tuple[str, str]] = []
    for wave, hhid, _ in HOUSEHOLDS:
        for residents in ('1', '0'):
            found.append((f'/households/{wave}/{hhid}/filmstrip?residents={residents}', 'raw'))
            found.append((f'/households/{wave}/{hhid}?residents={residents}', 'household'))
    for pid, wave, _ in PEOPLE:
        found.append((f'/people/{pid}/households?wave={wave}', 'person_households'))
    return found


def payload(body: str, kind: str) -> str:
    """The recorded text of a response: the body itself, or the page's family keys as compact JSON."""
    if kind == 'raw':
        return body
    data = json.loads(body)['data']
    return json.dumps({key: data[key] for key in PAGE_KEYS[kind]}, separators=(',', ':'), ensure_ascii=False)


def digest(text: str) -> dict[str, str | int]:
    """A payload's length and SHA-256: byte equality without keeping a megabyte of JSON in the repository."""
    encoded = text.encode()
    return {'length': len(encoded), 'sha256': hashlib.sha256(encoded).hexdigest()}


def capture() -> list[dict[str, str | int]]:
    with tempfile.TemporaryDirectory() as directory:
        client = create_app(Path(directory) / 'cohorts.sqlite').test_client()
        cases: list[dict[str, str | int]] = []
        for url, kind in requests():
            response = client.get(url, headers=JSON)
            if response.status_code != 200:
                raise SystemExit(f'{url} answered {response.status_code}')
            cases.append({'url': url, 'kind': kind, **digest(payload(response.get_data(as_text=True), kind))})
        return cases


def main(argv: list[str]) -> int:
    output = Path(argv[1]) if len(argv) > 1 else OUTPUT
    output.write_text(json.dumps(capture(), indent=1, ensure_ascii=False) + '\n', encoding='utf-8')
    print(f'wrote {output}')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv))
