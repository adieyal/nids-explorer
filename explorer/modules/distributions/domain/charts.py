"""Charts of a concept over a selection: one bar per state or bucket, or a crosstab against a second concept.

Counts are unweighted. Percentages are of the units whose value is observed; missing values are counted apart, by
reason. Every bar and cell carries its drill-down: the current filters ANDed with its own condition(s).
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Mapping
from dataclasses import dataclass
import math

from explorer.modules.concepts import Concept, Entity, Kind, MissingReason
from explorer.modules.rules import And, InRange, InStates, ViewWave

from .statistics import median, quantile

DEFAULT_BUCKETS = 8


@dataclass(frozen=True)
class Reading:
    """One unit's value of a concept: a state for a category, a value for a number or money, else a missing reason."""

    state: str | None = None
    value: float | None = None
    missing: MissingReason | None = None


type Condition = InStates | InRange


@dataclass(frozen=True)
class Category:
    """A bar, row or column: one state of a category concept, or one bucket of a number or money concept.

    A bucket's `condition` holds its bounds: the lower inclusive, the upper exclusive, `None` open.
    """

    key: str
    label: str
    condition: Condition


@dataclass(frozen=True)
class Bar:
    category: Category
    count: int
    percent: float | None
    drill: And


@dataclass(frozen=True)
class Distribution:
    """`total` counts the units with an observed value, the base of every percentage; `missing` counts the rest by
    reason, in `MissingReason` order, omitting reasons that do not occur. `median` and `quartiles` (the lower and upper
    quartile) are None for a category and for no observed values."""

    concept: Concept
    unit: Entity
    total: int
    bars: tuple[Bar, ...]
    missing: Mapping[MissingReason, int]
    median: float | None
    quartiles: tuple[float, float] | None


@dataclass(frozen=True)
class Cell:
    count: int
    row_percent: float | None
    drill: And


@dataclass(frozen=True)
class Crosstab:
    """Units observed in both concepts, by `concept`'s category (rows) and `by`'s (columns); `total` is their number
    and `missing` the number of units missing either value."""

    concept: Concept
    by: Concept
    unit: Entity
    rows: tuple[Category, ...]
    columns: tuple[Category, ...]
    cells: tuple[tuple[Cell, ...], ...]
    row_totals: tuple[int, ...]
    column_totals: tuple[int, ...]
    total: int
    missing: int


@dataclass(frozen=True)
class Axis:
    """A concept's categories over a selection. For a number or money concept, `edges` are the bucket edges and
    `below` says whether the first category is an open bucket under `edges[0]`, present only when values fall there."""

    concept: Concept
    categories: tuple[Category, ...]
    edges: tuple[float, ...]
    below: bool

    def position(self, reading: Reading) -> int:
        """The index of the category holding an observed reading."""
        if self.concept.kind is Kind.CATEGORY:
            for index, category in enumerate(self.categories):
                if category.key == reading.state:
                    return index
            raise ValueError(f'{self.concept.key} has no state {reading.state!r}')
        if reading.value is None:
            raise ValueError(f'{self.concept.key} reading {reading!r} has no value')
        if reading.value < self.edges[0]:
            return 0
        return bisect_right(self.edges, reading.value) - 1 + self.below


def chart_unit(*concepts: Concept) -> Entity:
    """Households when every concept describes households; otherwise people, each read with their household's values."""
    return Entity.HOUSEHOLD if all(concept.entity is Entity.HOUSEHOLD for concept in concepts) else Entity.PERSON


def axis(concept: Concept, values: Mapping[float, int]) -> Axis:
    """`values` counts the observed values of a number or money concept, which choose the buckets when the concept
    defines none; a category ignores them. A number concept with neither buckets nor values has no categories."""
    if concept.kind is Kind.CATEGORY:
        states = tuple(
            Category(state.key, state.label, InStates(concept.key, (state.key,), ViewWave()))
            for state in concept.states
        )
        return Axis(concept, states, (), False)
    whole = all(value.is_integer() for value in values)
    edges = concept.buckets or default_edges(values, whole)
    if not edges:
        return Axis(concept, (), (), False)
    below = any(value < edges[0] for value in values)
    whole = whole and all(edge.is_integer() for edge in edges)
    bounds: list[tuple[float | None, float | None]] = [(None, edges[0])] if below else []
    bounds.extend(zip(edges, (*edges[1:], None), strict=True))
    buckets = tuple(
        Category(_range_key(low, high), bucket_label(concept.kind, low, high, whole), _range(concept, low, high))
        for low, high in bounds
    )
    return Axis(concept, buckets, edges, below)


def _round_width(raw: float) -> float:
    """The smallest of 1, 2 or 5 times a power of ten that is at least `raw`; 1 when `raw` is not positive."""
    if raw <= 0:
        return 1.0
    power = 10.0 ** math.floor(math.log10(raw))
    return next(multiple * power for multiple in (1, 2, 5, 10) if multiple * power >= raw)


def default_edges(values: Mapping[float, int], whole: bool) -> tuple[float, ...]:
    """About `DEFAULT_BUCKETS` equal-width buckets from the 1st to the 99th percentile, with edges at multiples of a
    round width (1, 2 or 5 times a power of ten, at least 1 when every value is whole). The last bucket is open, and
    values under the first edge fall in an open bucket of their own (see `axis`), so outliers are never dropped.
    Equal percentiles give one bucket of width 1. Whole values never start under the smallest observed value, so a
    1–10 scale has no bucket for 0."""
    if not sum(values.values()):
        return ()
    low, high = percentile(values, 1), percentile(values, 99)
    width = _round_width((high - low) / DEFAULT_BUCKETS)
    if whole:
        width = max(width, 1.0)
    start = math.floor(low / width) * width
    if whole:
        start = max(start, min(values))
    count = max(1, math.ceil((high - start) / width))
    digits = max(0, -math.floor(math.log10(width)))
    return tuple(round(start + index * width, digits) for index in range(count))


def percentile(values: Mapping[float, int], percent: float) -> float:
    """The nearest-rank percentile: the smallest value at or above which `percent`% of the values lie."""
    count = sum(values.values())
    rank = max(1, math.ceil(percent / 100 * count))
    seen = 0
    for value in sorted(values):
        seen += values[value]
        if seen >= rank:
            return value
    raise ValueError('percentile of no values')


def bucket_label(kind: Kind, low: float | None, high: float | None, whole: bool) -> str:
    """How a bucket reads: '0–14', '3–4', '1' or '65+' for whole numbers, 'R0–<2,000' or 'R20,000+' for money,
    '1.5–<2' otherwise, and '<1' for the open bucket under the first edge. `whole` means every value and edge is a
    whole number, so [3, 5) holds exactly 3 and 4."""

    def text(value: float) -> str:
        return f'{int(value):,}' if value.is_integer() else f'{value:,}'

    currency = 'R' if kind is Kind.MONEY else ''
    if low is None:
        if high is None:
            raise ValueError('a bucket needs a bound')
        return f'<{currency}{text(high)}'
    if high is None:
        return f'{currency}{text(low)}+'
    if kind is Kind.NUMBER and whole:
        last = high - 1
        return text(low) if last == low else f'{text(low)}–{text(last)}'
    return f'{currency}{text(low)}–<{text(high)}'


def drill(current: And | None, *conditions: Condition) -> And:
    """The current filters ANDed with `conditions`, leaving out any already among them."""
    children = list(current.children) if current is not None else []
    children.extend(condition for condition in conditions if condition not in children)
    return And(tuple(children))


def distribution(concept: Concept, unit: Entity, counts: Mapping[Reading, int], current: And | None) -> Distribution:
    """`counts` holds how many units read each value of the concept. A state nobody holds has no bar; every bucket
    has one."""
    values = _observed(concept, counts)
    categories = axis(concept, values)
    tally = [0] * len(categories.categories)
    for reading, count in counts.items():
        if reading.missing is None:
            tally[categories.position(reading)] += count
    total = sum(tally)
    bars = tuple(
        Bar(
            categories.categories[index],
            tally[index],
            _percent(tally[index], total),
            drill(current, categories.categories[index].condition),
        )
        for index in _shown(categories, tally)
    )
    numeric = concept.kind is not Kind.CATEGORY and bool(values)
    middle = median(values) if numeric else None
    lower, upper = (quantile(values, 0.25), quantile(values, 0.75)) if numeric else (None, None)
    quartiles = (lower, upper) if lower is not None and upper is not None else None
    return Distribution(concept, unit, total, bars, _missing(counts), middle, quartiles)


def crosstab(
    concept: Concept, by: Concept, unit: Entity, counts: Mapping[tuple[Reading, Reading], int], current: And | None
) -> Crosstab:
    """`counts` holds how many units read each pair of values, `concept`'s first. Each concept's buckets come from all
    the units observed in it, whether or not they are observed in the other. A state nobody observed in both holds
    has no row or column; every bucket has one."""
    firsts: dict[Reading, int] = {}
    seconds: dict[Reading, int] = {}
    for (first, second), count in counts.items():
        firsts[first] = firsts.get(first, 0) + count
        seconds[second] = seconds.get(second, 0) + count
    rows = axis(concept, _observed(concept, firsts))
    columns = axis(by, _observed(by, seconds))
    tally = [[0] * len(columns.categories) for _ in rows.categories]
    missing = 0
    for (row, column), count in counts.items():
        if row.missing is not None or column.missing is not None:
            missing += count
            continue
        tally[rows.position(row)][columns.position(column)] += count
    shown_rows = _shown(rows, [sum(line) for line in tally])
    shown_columns = _shown(columns, [sum(line[index] for line in tally) for index in range(len(columns.categories))])
    row_totals = tuple(sum(tally[row]) for row in shown_rows)
    cells = tuple(
        tuple(
            Cell(
                tally[row][column],
                _percent(tally[row][column], row_total),
                drill(current, rows.categories[row].condition, columns.categories[column].condition),
            )
            for column in shown_columns
        )
        for row, row_total in zip(shown_rows, row_totals, strict=True)
    )
    return Crosstab(
        concept,
        by,
        unit,
        tuple(rows.categories[row] for row in shown_rows),
        tuple(columns.categories[column] for column in shown_columns),
        cells,
        row_totals,
        tuple(sum(tally[row][column] for row in shown_rows) for column in shown_columns),
        sum(row_totals),
        missing,
    )


def _shown(categories: Axis, totals: list[int]) -> list[int]:
    """The indices of the categories to show: every bucket, and the states someone holds."""
    if categories.concept.kind is not Kind.CATEGORY:
        return list(range(len(totals)))
    return [index for index, total in enumerate(totals) if total]


def _observed(concept: Concept, readings: Mapping[Reading, int]) -> dict[float, int]:
    """How often each observed value of a number or money concept occurs; empty for a category."""
    if concept.kind is Kind.CATEGORY:
        return {}
    found: dict[float, int] = {}
    for reading, count in readings.items():
        if reading.missing is None and reading.value is not None:
            found[reading.value] = found.get(reading.value, 0) + count
    return found


def _missing(counts: Mapping[Reading, int]) -> dict[MissingReason, int]:
    found = {reason: 0 for reason in MissingReason}
    for reading, count in counts.items():
        if reading.missing is not None:
            found[reading.missing] += count
    return {reason: count for reason, count in found.items() if count}


def _percent(count: int, total: int) -> float | None:
    return 100 * count / total if total else None


def _range(concept: Concept, low: float | None, high: float | None) -> InRange:
    return InRange(concept.key, low, high, False, ViewWave())


def _range_key(low: float | None, high: float | None) -> str:
    """The bucket as filter range text, e.g. '0..<15' or '65..'."""
    lower = '' if low is None else _number(low)
    upper = '' if high is None else f'<{_number(high)}'
    return f'{lower}..{upper}'


def _number(value: float) -> str:
    return str(int(value)) if value.is_integer() else repr(value)
