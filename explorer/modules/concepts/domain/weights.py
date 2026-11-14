"""Survey weights (ADR 0020): which kind of weight a view reads, the plan for reading it, and weighted tallies."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from .plan import ValuePlan


class WeightKind(StrEnum):
    CROSS_SECTIONAL = 'cs'
    PANEL = 'panel'


WEIGHT_CONCEPTS = {WeightKind.CROSS_SECTIONAL: 'household_weight', WeightKind.PANEL: 'panel_weight'}
"""The curated concept each kind of weight is read from (docs/design/phase7.md §2.3)."""


@dataclass(frozen=True)
class WeightPlan:
    kind: WeightKind
    wave: int  # the wave whose weight is read
    value: ValuePlan  # the weight concept's plan in that wave
    resident_only: bool  # cross-sectional: a person carries the household weight only when resident


@dataclass(frozen=True)
class Tally:
    n: int  # units counted
    weight: float  # their weight sum (equal to n when unweighted)
