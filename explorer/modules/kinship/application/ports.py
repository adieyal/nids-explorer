from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from ..domain.family import RosterRow
from ..domain.relatives import RelativeLink


class RosterReader(Protocol):
    def roster(self, wave: int, hhid: int) -> tuple[RosterRow, ...]:
        """The household's roster rows in pid order; empty for an unknown household."""
        ...

    def labels(self, wave: int, module: str, field: str) -> Mapping[int, str]:
        """The field's codebook in `wave`; empty when the dictionary has none."""
        ...

    def indexed(self, pids: frozenset[int]) -> frozenset[int]:
        """Which of `pids` have a person page."""
        ...


class RelativesReader(Protocol):
    def relatives(self, pid: int) -> tuple[tuple[int, int | None, tuple[RelativeLink, ...]], ...]:
        """Per wave in which the person has a record: (wave, resident hhid or None, links for mother, father,
        partner; a relation with neither an ID nor a code is omitted)."""
        ...


class DiagramRenderer(Protocol):
    def svg(self, dot: str) -> str:
        """Graphviz's SVG of `dot`; raises when Graphviz fails or times out."""
        ...
