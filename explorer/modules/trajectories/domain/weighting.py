"""How a weighted trajectory was weighted (docs/design/phase7.md §2.4, ADR 0020)."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from explorer.modules.concepts import Tally, WeightKind


@dataclass(frozen=True)
class Weighting:
    kind: WeightKind
    concept: str  # the weight concept read
    wave: int  # the wave whose weight each person carries
    covered: int  # people in the cohort who carry the weight
    uncovered: int  # people in the cohort left out for lacking it
    population: int  # the rounded weight sum of the covered people

    @classmethod
    def of(cls, kind: WeightKind, concept: str, wave: int, tallies: Iterable[Tally], uncovered: int) -> Weighting:
        covered, weight = 0, 0.0
        for tally in tallies:
            covered += tally.n
            weight += tally.weight
        return cls(kind, concept, wave, covered, uncovered, round(weight))
