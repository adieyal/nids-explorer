"""Run the explorer on loopback: uv run python -m explorer.

Several worker processes serve requests in parallel: most request time is Python holding the GIL, so threads in one
process do not. Gunicorn forks the workers before any app exists; each worker then builds its own app, with its own
DuckDB connections and warmed caches. The user store is migrated once, in a spawned process, before the workers start,
so this process never opens DuckDB and no connection is inherited across a fork. That process also reads the life
events' relations, which every worker would otherwise compute at once; the workers inherit them across the fork.
"""

import argparse
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
import sys
import traceback

from flask import Flask
from gunicorn.app.base import BaseApplication  # type: ignore[import-untyped]  # gunicorn ships no type hints

from .app import create_app
from .composition import STORE_PATH, Seeds, prepare_store

THREADS = 2  # per worker: a slow request (a rule check may run 30 s) does not block its worker's other requests


class Server(BaseApplication):  # type: ignore[misc]  # untyped base class
    def __init__(self, port: int, workers: int, seeds: Seeds) -> None:
        self._seeds = seeds
        self._options = {
            'bind': f'127.0.0.1:{port}',
            'workers': workers,
            'worker_class': 'gthread',
            'threads': THREADS,
            'accesslog': '-',
        }
        super().__init__()

    def load_config(self) -> None:
        for key, value in self._options.items():
            self.cfg.set(key, value)

    def load(self) -> Flask:
        """Runs in each worker, after the fork."""
        return create_app(warm=True, seeds=self._seeds)


def prepare_once() -> Seeds:
    with ProcessPoolExecutor(max_workers=1, mp_context=get_context('spawn')) as process:
        try:
            return process.submit(prepare_store, STORE_PATH).result()
        except Exception:
            traceback.print_exc()
            sys.exit(f'The user store {STORE_PATH} could not be migrated, or the life events read; see the error above.')


def main() -> None:
    parser = argparse.ArgumentParser(description='Run the local, read-only NIDS explorer')
    parser.add_argument('--port', type=int, default=8766)
    parser.add_argument('--workers', type=int, default=4, help='worker processes; 1 runs a single process')
    args = parser.parse_args()
    if args.workers < 1:
        parser.error('--workers must be at least 1')
    if args.workers == 1:
        create_app(warm=True).run(host='127.0.0.1', port=args.port, debug=False)
        return
    Server(args.port, args.workers, prepare_once()).run()


if __name__ == '__main__':
    main()
