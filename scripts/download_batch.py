"""Download a Dropbox batch, verifying size and Dropbox's block content hash."""
import concurrent.futures
import hashlib
import json
from pathlib import Path
import sys
import urllib.request
from typing import TypedDict

class DownloadEntry(TypedDict):
    path_display: str
    name: str
    download_url: str
    size: int
    content_hash: str

ROOT = Path(__file__).resolve().parents[1]

def download(entry: DownloadEntry) -> str:
    remote = str(entry['path_display'])
    relative = remote.removeprefix('/Data/nids/') if remote.startswith('/Data/nids/') else 'legacy/' + str(entry['name'])
    target = ROOT / 'data/raw/dropbox' / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = target.with_name(target.name + '.partial')
    digest = hashlib.sha256()
    with urllib.request.urlopen(str(entry['download_url']), timeout=180) as response, partial.open('wb') as output:
        while block := response.read(4 * 1024 * 1024):
            output.write(block)
            digest.update(hashlib.sha256(block).digest())
    if partial.stat().st_size != entry['size']:
        raise ValueError(f'{remote}: received {partial.stat().st_size} bytes, expected {entry["size"]}')
    if digest.hexdigest() != entry['content_hash']:
        raise ValueError(f'{remote}: content hash mismatch')
    partial.rename(target)
    return str(target.relative_to(ROOT))

if __name__ == '__main__':
    entries = json.loads(sys.argv[1])
    failures = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(download, entry) for entry in entries]
        for future in concurrent.futures.as_completed(futures):
            try:
                print('OK', future.result(), flush=True)
            except Exception as exc:
                print(type(exc).__name__, str(exc), flush=True)
                failures += 1
    if failures:
        raise SystemExit(f'{failures} downloads failed; obtain fresh links before retrying')
