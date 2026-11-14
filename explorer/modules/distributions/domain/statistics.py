"""Where a value sits among a comparison group's values, ties at the midpoint.

Counts may be weights: they act as frequencies, and whole-number counts give the results of counting units one by one
(docs/design/phase7.md §2.4).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from explorer.modules.concepts import ConceptValue, Source

from .weighting import Weighting

TOP_CATEGORIES = 4


@dataclass(frozen=True)
class NumericPosition:
    """`percentile` is 100 * (values strictly below + half the values equal) / count; None without a current value.
    Weighted, the counts are weight sums rounded to whole numbers; the percentile and median use the sums."""

    count: int
    percentile: float | None
    below: int
    equal: int
    above: int
    median: float | None


@dataclass(frozen=True)
class CategoryShare:
    """One bar of a category distribution; `value` is a source code, or a state key for a derived category, and None is
    the rest of the responses."""

    value: float | str | None
    count: int
    percent: float
    current: bool
    n: int | None = None  # weighted: the units counted, which `count` (a rounded weight sum) estimates


@dataclass(frozen=True)
class SamplePosition:
    """A record's place in its comparison group: the group of the source that holds its record, or else the group
    of the plan's first source; a derived concept has no source and one group. `current` None means no record."""

    source: Source | None
    current: ConceptValue | None
    total: int
    excluded: int
    numeric: NumericPosition | None
    categories: tuple[CategoryShare, ...]
    same_percent: float | None
    n: int | None = None  # weighted: the units in the group that carry the weight, which `total` estimates
    weighting: Weighting | None = None


def numeric_position(counts: Mapping[float, float], current: float | None) -> NumericPosition:
    count = sum(counts.values())
    if not count:
        return NumericPosition(0, None, 0, 0, 0, None)
    middle = median(counts)
    if current is None:
        return NumericPosition(round(count), None, 0, 0, 0, middle)
    below = sum(number for value, number in counts.items() if value < current)
    equal = counts.get(current, 0)
    return NumericPosition(
        round(count),
        100 * (below + equal / 2) / count,
        round(below),
        round(equal),
        round(count - below - equal),
        middle,
    )


def median(counts: Mapping[float, float]) -> float | None:
    """The smallest value whose cumulative count exceeds half the total, or the mean of it and the next value when the
    cumulative count equals half the total exactly: the middle value, or the mean of the two middle values, of the
    values the counts expand to."""
    total = sum(counts.values())
    if not total:
        return None
    half = total / 2
    values = [value for value in sorted(counts) if counts[value] > 0]
    seen = 0.0
    for index, value in enumerate(values):
        seen += counts[value]
        if seen > half:
            return value
        if seen == half:
            return (value + values[index + 1]) / 2
    raise ValueError('median of counts that do not add up')


def quantile(counts: Mapping[float, float], share: float) -> float | None:
    """The value `share` (0..1) of the way through the sorted values the counts expand to, interpolating linearly
    between neighbours; `quantile(counts, 0.5)` is the median. Each value occupies a span of the cumulative count as
    wide as its count, and the position is `(total - 1) * share`."""
    total = sum(counts.values())
    if not total:
        return None
    position = max(0.0, (total - 1) * share)
    lower = int(position)
    values = [value for value in sorted(counts) if counts[value] > 0]

    def at(point: float) -> float:
        seen = 0.0
        for value in values:
            seen += counts[value]
            if point < seen:
                return value
        return values[-1]

    first = at(lower)
    return first + (position - lower) * (at(lower + 1) - first)


def category_shares[Key: (float, str)](
    counts: Mapping[Key, float], current: Key | None, units: Mapping[Key, int] | None = None
) -> tuple[CategoryShare, ...]:
    """The most frequent categories, the current one if it is not among them, and the rest; `units` are the numbers of
    units behind weighted counts, which each share then carries as `n`.

    Equal counts keep the order of `counts`.
    """
    total = sum(counts.values())
    ranked = sorted(counts, key=lambda value: counts[value], reverse=True)
    selected = ranked[:TOP_CATEGORIES]
    if current is not None and current in counts and current not in selected:
        selected.append(current)
    shares = [
        CategoryShare(
            value,
            round(counts[value]),
            100 * counts[value] / total,
            value == current,
            units[value] if units is not None else None,
        )
        for value in selected
    ]
    rest = [value for value in ranked if value not in selected]
    weight = sum(counts[value] for value in rest)
    if weight:
        shares.append(
            CategoryShare(
                None,
                round(weight),
                100 * weight / total,
                False,
                sum(units[value] for value in rest) if units is not None else None,
            )
        )
    return tuple(shares)


def same_percent[Key: (float, str)](counts: Mapping[Key, float], current: Key | None) -> float | None:
    total = sum(counts.values())
    return 100 * counts.get(current, 0) / total if current is not None and total else None
