from __future__ import annotations

from threading import Lock

from .application.errors import HouseholdNotFound
from .application.ports import HouseholdLinks
from .application.use_cases import filmstrip
from .domain.continuity import Frame, Link
from .domain.network import HouseholdNetwork, build_network, components

type Household = tuple[int, int]  # (wave, hhid)
type ComponentIndex = tuple[dict[Household, int], dict[int, frozenset[Household]], dict[int, list[Link]]]


class HouseholdsFacade:
    def __init__(self, links: HouseholdLinks) -> None:
        self._links = links
        self._lock = Lock()
        self._index: ComponentIndex | None = None

    @classmethod
    def from_ports(cls, *, links: HouseholdLinks) -> HouseholdsFacade:
        return cls(links)

    def filmstrip(self, wave: int, hhid: int) -> tuple[Frame, ...]:
        """The main line through household `hhid` of `wave`: one frame per wave, the household's in `wave`."""
        return filmstrip(self._links, wave, hhid)

    def network(self, wave: int, hhid: int) -> HouseholdNetwork:
        """The households connected to household `hhid` of `wave` across the waves. Raises `HouseholdNotFound`."""
        component_of, members_of, links_of = self._component_index()
        component = component_of.get((wave, hhid))
        members = frozenset({(wave, hhid)}) if component is None else members_of[component]
        residents = self._links.residents(members)
        if (wave, hhid) not in residents:
            raise HouseholdNotFound(f'Household {hhid} was not found in wave {wave}.')
        return build_network((wave, hhid), members, residents, () if component is None else links_of[component])

    def warm(self) -> None:
        """Builds the component index now, instead of at the first `network` call."""
        self._component_index()

    def _component_index(self) -> ComponentIndex:
        """Component of each linked household, each component's households and its links; built once per process."""
        with self._lock:
            if self._index is None:
                links = self._links.all_links()
                component_of = dict(components(links))
                members: dict[int, set[Household]] = {}
                for household, component in component_of.items():
                    members.setdefault(component, set()).add(household)
                links_of: dict[int, list[Link]] = {}
                for link in links:
                    links_of.setdefault(component_of[link.from_wave, link.from_hhid], []).append(link)
                self._index = (component_of, {key: frozenset(value) for key, value in members.items()}, links_of)
            return self._index
