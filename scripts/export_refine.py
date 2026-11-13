"""Export the visible columns of the preserved Google Refine project, without executing its history."""
from __future__ import annotations

import csv
import io
import json
from pathlib import Path
import tarfile
from typing import TypedDict
import zipfile

ROOT = Path(__file__).resolve().parents[1]

class Column(TypedDict):
    cellIndex: int
    name: str

class Cell(TypedDict):
    v: str | int | float | bool | None

class Row(TypedDict):
    cells: list[Cell | None]

def main() -> None:
    archive = ROOT / 'data/raw/dropbox/legacy/fulldata-csv.google-refine.tar.gz'
    with tarfile.open(archive) as tar:
        member = tar.extractfile('data.zip')
        if member is None:
            raise ValueError('Missing data.zip in Refine archive')
        with zipfile.ZipFile(io.BytesIO(member.read())) as zipped:
            lines = zipped.read('data.txt').decode('utf-8').splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith('columnCount='))
    count = int(lines[start].split('=')[1])
    columns: list[Column] = [json.loads(line) for line in lines[start+1:start+1+count]]
    row_start = next(i for i, line in enumerate(lines) if line.startswith('rowCount='))
    expected = int(lines[row_start].split('=')[1])
    output = ROOT / 'data/derived/legacy'
    output.mkdir(exist_ok=True)
    actual = 0
    with (output / 'wave2_occupation_refine.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow([column['name'] for column in columns])
        for line in lines[row_start+1:]:
            row: Row = json.loads(line)
            cells = row['cells']
            writer.writerow([cells[c['cellIndex']]['v'] if c['cellIndex'] < len(cells) and cells[c['cellIndex']] is not None else None for c in columns])
            actual += 1
    if actual != expected:
        raise ValueError(f'Refine row count: expected {expected}, found {actual}')
    history_start = lines.index('history=')
    history = [json.loads(line) for line in lines[history_start+2:lines.index('/e/', history_start)] if line.startswith('{')]
    (output / 'refine_history.json').write_text(json.dumps(history, indent=2) + '\n')
    print(f'PASS: {actual:,} rows, {count} columns, {len(history)} history entries; no automatic cross-release linkage')

if __name__ == '__main__':
    main()
