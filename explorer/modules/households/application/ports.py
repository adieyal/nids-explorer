from __future__ import annotations

from collections.abc import Mapping
from typing import Protocol

from ..domain.continuity import Link


class HouseholdLinks(Protocol):
    def links(self, wave: int, hhid: int) -> tuple[Link, ...]:
        """household_transitions rows touching (wave, hhid), in either direction."""
        ...

    def all_links(self) -> tuple[Link, ...]:
        """Every adjacent-wave household_transitions row."""
        ...

    def residents(self, households: frozenset[tuple[int, int]]) -> Mapping[tuple[int, int], tuple[int, ...]]:
        """Resident pids, ascending, of each given (wave, hhid) that is a household of its wave; others are absent."""
        ...
