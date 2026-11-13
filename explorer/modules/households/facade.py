from __future__ import annotations

from .application.ports import HouseholdLinks
from .domain.continuity import Frame


class HouseholdsFacade:
    """Contract stub: PR D replaces this file with the facade of docs/design/phase3.md §3."""

    def __init__(self, links: HouseholdLinks) -> None:
        self._links = links

    @classmethod
    def from_ports(cls, *, links: HouseholdLinks) -> HouseholdsFacade:
        return cls(links)

    def filmstrip(self, wave: int, hhid: int) -> tuple[Frame, ...]:
        raise NotImplementedError
