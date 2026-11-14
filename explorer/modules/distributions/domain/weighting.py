"""How a weighted estimate was made: which weight, and how many of the units in scope carry it (ADR 0020)."""

from __future__ import annotations

from dataclasses import dataclass

from explorer.modules.concepts import WeightKind


@dataclass(frozen=True)
class Weighting:
    kind: WeightKind
    concept: str  # the weight concept
    wave: int  # the wave whose weight is read
    covered: int  # units in scope that carry the weight
    uncovered: int  # units in scope left out for lacking it
    population: int  # the rounded weight sum of the covered units
