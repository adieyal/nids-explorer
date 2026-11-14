"""Household continuity: the main line through a household across the four waves (ADR 0007)."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass

WAVES = (1, 2, 3, 4)


@dataclass(frozen=True)
class Link:
    from_wave: int
    from_hhid: int
    to_wave: int
    to_hhid: int
    shared: int  # resident overlap, household_transitions


@dataclass(frozen=True)
class Frame:
    wave: int
    hhid: int | None  # None: the main line does not reach this wave
    shared: int | None  # residents shared with the previous frame towards the anchor; None for the anchor


def main_line(anchor_wave: int, anchor_hhid: int, links: Callable[[int, int], tuple[Link, ...]]) -> tuple[Frame, ...]:
    """Four frames, WAVES order. From the anchor, step forward and backward one wave at a time to the linked
    household sharing the most residents (ties: lower hhid); stop when there is none."""
    if anchor_wave not in WAVES:
        raise ValueError(f'there is no wave {anchor_wave}')
    frames = {anchor_wave: Frame(anchor_wave, anchor_hhid, None)}
    for step in (1, -1):
        wave, hhid = anchor_wave, anchor_hhid
        while wave + step in WAVES:
            target = wave + step
            candidates = [
                (link.shared, other)
                for link in links(wave, hhid)
                if (other := _linked(link, wave, hhid, target)) is not None
            ]
            if not candidates:
                break
            shared, hhid = max(candidates, key=lambda candidate: (candidate[0], -candidate[1]))
            frames[target] = Frame(target, hhid, shared)
            wave = target
    return tuple(frames.get(wave, Frame(wave, None, None)) for wave in WAVES)


def _linked(link: Link, wave: int, hhid: int, target: int) -> int | None:
    """The household in `target` that `link` connects to (wave, hhid), if it does."""
    if (link.from_wave, link.from_hhid, link.to_wave) == (wave, hhid, target):
        return link.to_hhid
    if (link.to_wave, link.to_hhid, link.from_wave) == (wave, hhid, target):
        return link.from_hhid
    return None


def continuing(links: Iterable[Link]) -> frozenset[tuple[int, int, int, int]]:
    """(from_wave, from_hhid, to_wave, to_hhid) of each link whose households are each other's best match by shared
    residents (ties: lower hhid), computed separately for every pair of waves present in `links` (§3.1)."""
    by_waves: defaultdict[tuple[int, int], list[Link]] = defaultdict(list)
    for link in links:
        by_waves[link.from_wave, link.to_wave].append(link)
    found: set[tuple[int, int, int, int]] = set()
    for pair in by_waves.values():
        successor: dict[int, Link] = {}
        predecessor: dict[int, Link] = {}
        for link in pair:
            successor[link.from_hhid] = max(
                (link, successor.get(link.from_hhid, link)), key=lambda each: (each.shared, -each.to_hhid)
            )
            predecessor[link.to_hhid] = max(
                (link, predecessor.get(link.to_hhid, link)), key=lambda each: (each.shared, -each.from_hhid)
            )
        found.update(
            (link.from_wave, link.from_hhid, link.to_wave, link.to_hhid)
            for link in successor.values()
            if predecessor[link.to_hhid] == link
        )
    return frozenset(found)
