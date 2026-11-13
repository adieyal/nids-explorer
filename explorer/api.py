"""Typed page results shared with the JSON frontend."""
from dataclasses import dataclass
from typing import Literal

from .cohorts import WaveSnapshot
from .family import FamilyGraph
from .layout import FamilyLayout

type ResidencyView = Literal['0', '1']
RESIDENCY_VIEWS: tuple[ResidencyView, ...] = ('0', '1')


@dataclass(frozen=True)
class CohortSummary:
    baseline_wave: int
    size: int
    snapshots: tuple[WaveSnapshot, ...]


@dataclass(frozen=True)
class FamilySnapshot:
    wave: int
    hhid: int
    residents: ResidencyView
    family: FamilyGraph
    layout: FamilyLayout
