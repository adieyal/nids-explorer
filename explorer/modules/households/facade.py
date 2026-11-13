from __future__ import annotations

from .application.ports import HouseholdLinks
from .application.use_cases import filmstrip
from .domain.continuity import Frame


class HouseholdsFacade:
    def __init__(self, links: HouseholdLinks) -> None:
        self._links = links

    @classmethod
    def from_ports(cls, *, links: HouseholdLinks) -> HouseholdsFacade:
        return cls(links)

    def filmstrip(self, wave: int, hhid: int) -> tuple[Frame, ...]:
        """The main line through household `hhid` of `wave`: one frame per wave, the household's in `wave`."""
        return filmstrip(self._links, wave, hhid)
