from __future__ import annotations

from ..domain.continuity import Frame, main_line
from .ports import HouseholdLinks


def filmstrip(links: HouseholdLinks, wave: int, hhid: int) -> tuple[Frame, ...]:
    return main_line(wave, hhid, links.links)
