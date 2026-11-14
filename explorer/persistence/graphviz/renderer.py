"""Renders family diagrams by running Graphviz's `dot` program."""

from __future__ import annotations

import subprocess

TIMEOUT_SECONDS = 5


class GraphvizRenderer:
    def svg(self, dot: str) -> str:
        """Raises `subprocess.CalledProcessError` when `dot` fails and `subprocess.TimeoutExpired` after 5 s."""
        result = subprocess.run(
            ['dot', '-Tsvg'], input=dot, capture_output=True, text=True, check=True, timeout=TIMEOUT_SECONDS
        )
        return result.stdout
