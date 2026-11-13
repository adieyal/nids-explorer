"""Verify every local source against the Dropbox metadata and write a manifest."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import TypedDict

ROOT = Path(__file__).resolve().parents[1]

class SourceFile(TypedDict):
    path_display: str
    name: str
    size: int
    content_hash: str

def main() -> None:
    sources: list[SourceFile] = json.loads((ROOT / 'data/raw/download_metadata.json').read_text())
    records: list[dict[str, str | int]] = []
    for source in sources:
        remote = source['path_display']
        relative = remote.removeprefix('/Data/nids/') if remote.startswith('/Data/nids/') else 'legacy/' + source['name']
        local = ROOT / 'data/raw/dropbox' / relative
        digest = hashlib.sha256()
        with local.open('rb') as stream:
            while block := stream.read(4 * 1024 * 1024):
                digest.update(hashlib.sha256(block).digest())
        if local.stat().st_size != source['size'] or digest.hexdigest() != source['content_hash']:
            raise ValueError(f'Verification failed: {local}')
        records.append(dict(source_path=remote, local_path=str(local.relative_to(ROOT)),
                            size=source['size'], dropbox_content_hash=digest.hexdigest()))
    if list((ROOT / 'data/raw/dropbox').rglob('*.partial')):
        raise ValueError('Incomplete .partial files remain')
    (ROOT / 'data/raw/manifest.jsonl').write_text(''.join(json.dumps(record) + '\n' for record in records))
    print(f'PASS: {len(records)} files, {sum(int(record["size"]) for record in records):,} bytes; all Dropbox hashes match')

if __name__ == '__main__':
    main()
