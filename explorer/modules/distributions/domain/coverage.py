"""Coverage: how a concept's values in one wave split into observed values, by state, and missing values, by reason."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from explorer.modules.concepts import Concept, Kind, MissingReason

type Outcome = tuple[str | None, MissingReason | None]


@dataclass(frozen=True)
class WaveCoverage:
    """Counts over everyone with a record in one of the concept's sources in `wave`.

    `states` counts observed values by state, every state included, for a category concept, and is None otherwise.
    `missing` counts missing values by reason, in `MissingReason` order, omitting reasons that do not occur.
    """

    wave: int
    observed: int
    states: Mapping[str, int] | None
    missing: Mapping[MissingReason, int]


def wave_coverage(concept: Concept, wave: int, outcomes: Mapping[Outcome, int]) -> WaveCoverage:
    """`outcomes` counts the concept relation's rows by state and missing reason."""
    observed = sum(count for (_, reason), count in outcomes.items() if reason is None)
    reasons = {
        reason: sum(count for (_, found), count in outcomes.items() if found is reason) for reason in MissingReason
    }
    states = (
        {state.key: outcomes.get((state.key, None), 0) for state in concept.states}
        if concept.kind is Kind.CATEGORY
        else None
    )
    return WaveCoverage(wave, observed, states, {reason: count for reason, count in reasons.items() if count})
