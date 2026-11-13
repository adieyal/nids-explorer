from __future__ import annotations

from typing import Protocol

from ..domain.continuity import Link


class HouseholdLinks(Protocol):
    def links(self, wave: int, hhid: int) -> tuple[Link, ...]:
        """household_transitions rows touching (wave, hhid), in either direction."""
        ...
