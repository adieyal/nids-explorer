"""Where a value sits among a comparison group's values: unweighted counts, ties at the midpoint."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from explorer.modules.concepts import ConceptValue, Source

TOP_CATEGORIES = 4


@dataclass(frozen=True)
class NumericPosition:
    """`percentile` is 100 * (values strictly below + half the values equal) / count; None without a current value."""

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


def numeric_position(counts: Mapping[float, int], current: float | None) -> NumericPosition:
    count = sum(counts.values())
    if not count:
        return NumericPosition(0, None, 0, 0, 0, None)
    middle = median(counts)
    if current is None:
        return NumericPosition(count, None, 0, 0, 0, middle)
    below = sum(number for value, number in counts.items() if value < current)
    equal = counts.get(current, 0)
    return NumericPosition(count, 100 * (below + equal / 2) / count, below, equal, count - below - equal, middle)


def median(counts: Mapping[float, int]) -> float | None:
    """The middle value, or the mean of the two middle values, of the values the counts expand to."""
    count = sum(counts.values())
    if not count:
        return None
    wanted = (count // 2,) if count % 2 else (count // 2 - 1, count // 2)
    found: list[float] = []
    seen = 0
    for value in sorted(counts):
        seen += counts[value]
        while len(found) < len(wanted) and wanted[len(found)] < seen:
            found.append(value)
    return found[0] if len(found) == 1 else (found[0] + found[1]) / 2


def quantile(counts: Mapping[float, int], share: float) -> float | None:
    """The value `share` (0..1) of the way through the sorted values the counts expand to, interpolating linearly
    between neighbours; `quantile(counts, 0.5)` is the median."""
    count = sum(counts.values())
    if not count:
        return None
    position = (count - 1) * share
    lower = int(position)
    wanted = (lower, min(lower + 1, count - 1))
    found: list[float] = []
    seen = 0
    for value in sorted(counts):
        seen += counts[value]
        while len(found) < len(wanted) and wanted[len(found)] < seen:
            found.append(value)
    return found[0] + (position - lower) * (found[1] - found[0])


def category_shares[Key: (float, str)](counts: Mapping[Key, int], current: Key | None) -> tuple[CategoryShare, ...]:
    """The most frequent categories, the current one if it is not among them, and the rest.

    Equal counts keep the order of `counts`.
    """
    total = sum(counts.values())
    ranked = sorted(counts, key=lambda value: counts[value], reverse=True)
    selected = ranked[:TOP_CATEGORIES]
    if current is not None and current in counts and current not in selected:
        selected.append(current)
    shares = [CategoryShare(value, counts[value], 100 * counts[value] / total, value == current) for value in selected]
    rest = total - sum(share.count for share in shares)
    if rest:
        shares.append(CategoryShare(None, rest, 100 * rest / total, False))
    return tuple(shares)


def same_percent[Key: (float, str)](counts: Mapping[Key, int], current: Key | None) -> float | None:
    total = sum(counts.values())
    return 100 * counts.get(current, 0) / total if current is not None and total else None
