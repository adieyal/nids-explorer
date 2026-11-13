"""Bin edges for number and money trajectories: the concept's fixed buckets, or quintiles of the cohort's values."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from explorer.modules.concepts import Concept, Kind
from explorer.modules.distributions import percentile

from .observations import MAX_VALUE_STATES, WAVES, InvalidTrajectory

QUANTILE_GROUPS = 5


class Binning(StrEnum):
    FIXED = 'fixed'
    BASELINE = 'baseline'
    WAVE = 'wave'


def default_binning(concept: Concept) -> Binning | None:
    """None for a category; else fixed bins when the concept has buckets, else baseline quintiles."""
    if concept.kind is Kind.CATEGORY:
        return None
    return Binning.FIXED if concept.buckets else Binning.BASELINE


def quantile_edges(values: Mapping[float, int], groups: int = QUANTILE_GROUPS) -> tuple[float, ...]:
    """The lower edges of `groups` groups of the observed values (unweighted counts).

    The first edge is the smallest observed value; edge k is the smallest observed value above the nearest-rank
    percentile 100·k/groups. Ties can repeat an edge, which leaves a group empty, and edges stop where no value lies
    above the percentile, so later groups are empty too. No values give no edges."""
    observed = {value: count for value, count in values.items() if count > 0}
    if not observed:
        return ()
    ordered = sorted(observed)
    edges = [ordered[0]]
    for group in range(1, groups):
        cut = percentile(observed, 100 * group / groups)
        above = next((value for value in ordered if value > cut), None)
        if above is None:
            break
        edges.append(above)
    return tuple(edges)


def bin_edges(
    concept: Concept, binning: Binning, values_by_wave: Mapping[int, Mapping[float, int]], baseline_wave: int
) -> dict[int, tuple[float, ...]]:
    """The ascending lower bin edges in each wave. `values_by_wave` holds the cohort's observed values: the baseline
    wave's for baseline quintiles, every wave's for wave quintiles; fixed bins ignore it."""
    if concept.kind is Kind.CATEGORY:
        raise InvalidTrajectory(f'{concept.key} is a category; binning applies to numbers only.')
    if binning is Binning.FIXED:
        if not concept.buckets:
            raise InvalidTrajectory(f'{concept.key} has no fixed buckets; choose baseline or wave quintiles.')
        if len(concept.buckets) > MAX_VALUE_STATES - 1:
            raise InvalidTrajectory(
                f'{concept.key} has {len(concept.buckets)} bucket edges, more than the {MAX_VALUE_STATES} states a '
                'trajectory can show; choose baseline or wave quintiles.'
            )
        return dict.fromkeys(WAVES, concept.buckets)
    if binning is Binning.BASELINE:
        edges = tuple(sorted(set(quantile_edges(values_by_wave.get(baseline_wave, {})))))
        if not edges:
            raise InvalidTrajectory(
                f'{concept.key} has no observed values in wave {baseline_wave}; choose wave quintiles.'
            )
        return dict.fromkeys(WAVES, edges)
    return {wave: quantile_edges(values_by_wave.get(wave, {})) for wave in WAVES}
