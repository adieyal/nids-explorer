from __future__ import annotations

from typing import Protocol

from explorer.modules.concepts import ConceptValue


class ConceptReadings(Protocol):  # satisfied by ConceptsFacade
    def values(self, key: str, wave: int, persons: frozenset[int] | None = None) -> tuple[ConceptValue, ...]:
        """The concept relation in `wave`, for everyone or for `persons`."""
        ...
