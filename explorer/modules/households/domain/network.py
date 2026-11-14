"""The household continuity network: the households connected to one household across the waves (phase6 §6)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from .continuity import Link, continuing, main_line


@dataclass(frozen=True)
class HouseholdNode:
    wave: int
    hhid: int
    residents: tuple[int, ...]  # resident pids, ascending


@dataclass(frozen=True)
class NetworkLink:
    first: int  # node index, earlier wave
    second: int  # node index, the next wave
    shared: tuple[int, ...]  # pids resident in both, ascending
    continues: bool


@dataclass(frozen=True)
class HouseholdNetwork:
    anchor: int  # node index
    nodes: tuple[HouseholdNode, ...]  # ordered by wave, then hhid
    links: tuple[NetworkLink, ...]  # ordered by (first, second)
    main_line: tuple[int | None, ...]  # four entries: the filmstrip's frame per wave as a node index


def components(links: Iterable[Link]) -> Mapping[tuple[int, int], int]:
    """Component id per household over adjacent-wave links (union-find). Ids count up in (wave, hhid) order of each
    component's first household; households in no link are absent."""
    parent: dict[tuple[int, int], tuple[int, int]] = {}

    def find(household: tuple[int, int]) -> tuple[int, int]:
        parent.setdefault(household, household)
        while parent[household] != household:
            parent[household] = parent[parent[household]]
            household = parent[household]
        return household

    for link in links:
        parent[find((link.from_wave, link.from_hhid))] = find((link.to_wave, link.to_hhid))
    ids: dict[tuple[int, int], int] = {}
    return {household: ids.setdefault(find(household), len(ids)) for household in sorted(parent)}


def build_network(
    anchor: tuple[int, int],
    members: frozenset[tuple[int, int]],
    residents: Mapping[tuple[int, int], tuple[int, ...]],
    links: Iterable[Link],
) -> HouseholdNetwork:
    """The anchor's component; `main_line` from continuity.main_line over the same links."""
    links = tuple(links)
    order = sorted(members)
    index = {household: position for position, household in enumerate(order)}
    nodes = tuple(HouseholdNode(wave, hhid, residents[wave, hhid]) for wave, hhid in order)
    continuations = continuing(links)
    network_links = tuple(
        sorted(
            (
                NetworkLink(
                    index[link.from_wave, link.from_hhid],
                    index[link.to_wave, link.to_hhid],
                    tuple(
                        sorted(
                            set(residents[link.from_wave, link.from_hhid]) & set(residents[link.to_wave, link.to_hhid])
                        )
                    ),
                    (link.from_wave, link.from_hhid, link.to_wave, link.to_hhid) in continuations,
                )
                for link in links
            ),
            key=lambda found: (found.first, found.second),
        )
    )
    touching: defaultdict[tuple[int, int], list[Link]] = defaultdict(list)
    for link in links:
        touching[link.from_wave, link.from_hhid].append(link)
        touching[link.to_wave, link.to_hhid].append(link)
    frames = main_line(anchor[0], anchor[1], lambda wave, hhid: tuple(touching[wave, hhid]))
    return HouseholdNetwork(
        anchor=index[anchor],
        nodes=nodes,
        links=network_links,
        main_line=tuple(None if frame.hhid is None else index[frame.wave, frame.hhid] for frame in frames),
    )
