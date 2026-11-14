"""Charts of a concept over a selection: one bar per state or bucket, or a crosstab against a second concept.

Counts are of units. Percentages are of the units whose value is observed; missing values are counted apart, by
reason. Every bar and cell carries its drill-down: the current filters ANDed with its own condition(s).

A weighted chart takes each reading's units and weight sum (`Tally`); weights act as frequencies (docs/design/phase7.md
§2.4). Its counts are weight sums rounded to whole numbers, its percentages come from the unrounded sums, and `n` fields
hold the units behind each count. The axis (states, buckets, quintile edges) comes from the units alone, so weighting
never changes it. An unweighted chart has no `n` fields.

A comparison counts two selections on one axis, built from their merged counts (docs/design/phase4.md §5): a bucket
covers both sides' values and a state either side holds has a bar, so side A may gain empty bars.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import reduce
import math

from explorer.modules.concepts import Concept, Entity, Kind, MissingReason, Tally
from explorer.modules.rules import And, InRange, InStates, ViewWave

from .statistics import median, quantile
from .weighting import Weighting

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
    n: int | None = None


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
    n: int | None = None  # weighted: the units counted in `total`, and in `missing` by reason
    missing_n: Mapping[MissingReason, int] | None = None
    weighting: Weighting | None = None


@dataclass(frozen=True)
class Cell:
    count: int
    row_percent: float | None
    drill: And
    n: int | None = None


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
    row_n: tuple[int, ...] | None = None  # weighted: the units behind each total, and the units missing either value
    column_n: tuple[int, ...] | None = None
    n: int | None = None
    missing_n: int | None = None
    weighting: Weighting | None = None


@dataclass(frozen=True)
class SideCounts:
    """Side B of a compared distribution, one count and percentage per bar of side A; `median` is None for a
    category."""

    total: int
    counts: tuple[int, ...]
    percents: tuple[float | None, ...]
    missing: Mapping[MissingReason, int]
    median: float | None
    n: int | None = None  # weighted: the units behind `total`, each count and `missing`
    counts_n: tuple[int, ...] | None = None
    missing_n: Mapping[MissingReason, int] | None = None
    weighting: Weighting | None = None


@dataclass(frozen=True)
class Comparison:
    a: Distribution
    b: SideCounts


@dataclass(frozen=True)
class SideCell:
    count: int
    row_percent: float | None
    n: int | None = None


@dataclass(frozen=True)
class CrosstabSide:
    """Side B of a compared crosstab, aligned to side A's rows and columns."""

    total: int
    cells: tuple[tuple[SideCell, ...], ...]
    row_totals: tuple[int, ...]
    column_totals: tuple[int, ...]
    missing: int
    row_n: tuple[int, ...] | None = None
    column_n: tuple[int, ...] | None = None
    n: int | None = None
    missing_n: int | None = None
    weighting: Weighting | None = None


@dataclass(frozen=True)
class CrosstabComparison:
    a: Crosstab
    b: CrosstabSide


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


NO_UNITS = Tally(0, 0.0)


def distribution(concept: Concept, unit: Entity, counts: Mapping[Reading, int], current: And | None) -> Distribution:
    """`counts` holds how many units read each value of the concept. A state nobody holds has no bar; every bucket
    has one."""
    return _distribution(concept, unit, _exact(counts), None, current)


def weighted_distribution(
    concept: Concept, unit: Entity, tallies: Mapping[Reading, Tally], weighting: Weighting, current: And | None
) -> Distribution:
    """`distribution` of the units that carry the weight: `tallies` hold the units and weight sum of each reading."""
    return _distribution(concept, unit, tallies, weighting, current)


def compare_distribution(
    concept: Concept,
    unit: Entity,
    counts_a: Mapping[Reading, int],
    counts_b: Mapping[Reading, int],
    current: And | None,
) -> Comparison:
    """Both sides on the axis of their merged counts; a state has a bar if either side holds it."""
    return _comparison(concept, unit, _exact(counts_a), _exact(counts_b), None, None, current)


def weighted_compare_distribution(
    concept: Concept,
    unit: Entity,
    tallies_a: Mapping[Reading, Tally],
    tallies_b: Mapping[Reading, Tally],
    weighting_a: Weighting,
    weighting_b: Weighting,
    current: And | None,
) -> Comparison:
    """`compare_distribution` of the units that carry the weight; the axis still comes from the units alone."""
    return _comparison(concept, unit, tallies_a, tallies_b, weighting_a, weighting_b, current)


def crosstab(
    concept: Concept, by: Concept, unit: Entity, counts: Mapping[tuple[Reading, Reading], int], current: And | None
) -> Crosstab:
    """`counts` holds how many units read each pair of values, `concept`'s first. Each concept's buckets come from all
    the units observed in it, whether or not they are observed in the other. A state nobody observed in both holds
    has no row or column; every bucket has one."""
    return _crosstab_of(concept, by, unit, _exact(counts), None, current)


def weighted_crosstab(
    concept: Concept,
    by: Concept,
    unit: Entity,
    tallies: Mapping[tuple[Reading, Reading], Tally],
    weighting: Weighting,
    current: And | None,
) -> Crosstab:
    """`crosstab` of the units that carry the weight."""
    return _crosstab_of(concept, by, unit, tallies, weighting, current)


def compare_crosstab(
    concept: Concept,
    by: Concept,
    unit: Entity,
    counts_a: Mapping[tuple[Reading, Reading], int],
    counts_b: Mapping[tuple[Reading, Reading], int],
    current: And | None,
) -> CrosstabComparison:
    """Both sides on the rows and columns of their merged counts; a state has a row or column if either side
    observed it in both concepts."""
    return _cross_comparison(concept, by, unit, _exact(counts_a), _exact(counts_b), None, None, current)


def weighted_compare_crosstab(
    concept: Concept,
    by: Concept,
    unit: Entity,
    tallies_a: Mapping[tuple[Reading, Reading], Tally],
    tallies_b: Mapping[tuple[Reading, Reading], Tally],
    weighting_a: Weighting,
    weighting_b: Weighting,
    current: And | None,
) -> CrosstabComparison:
    """`compare_crosstab` of the units that carry the weight."""
    return _cross_comparison(concept, by, unit, tallies_a, tallies_b, weighting_a, weighting_b, current)


def _distribution(
    concept: Concept, unit: Entity, counts: Mapping[Reading, Tally], weighting: Weighting | None, current: And | None
) -> Distribution:
    categories = axis(concept, _units(_observed(concept, counts)))
    tally = _tally(categories, counts)
    return _distribution_over(concept, unit, categories, tally, _shown(categories, tally), counts, weighting, current)


def _comparison(
    concept: Concept,
    unit: Entity,
    counts_a: Mapping[Reading, Tally],
    counts_b: Mapping[Reading, Tally],
    weighting_a: Weighting | None,
    weighting_b: Weighting | None,
    current: And | None,
) -> Comparison:
    categories = axis(concept, _units(_observed(concept, _merged(counts_a, counts_b))))
    tally_a, tally_b = _tally(categories, counts_a), _tally(categories, counts_b)
    shown = _shown(categories, [_plus(a, b) for a, b in zip(tally_a, tally_b, strict=True)])
    total = _sum(tally_b)
    missing = _missing(counts_b)
    side = SideCounts(
        round(total.weight),
        tuple(round(tally_b[index].weight) for index in shown),
        tuple(_percent(tally_b[index].weight, total.weight) for index in shown),
        _estimates(missing),
        _median(concept, counts_b),
        _n(total, weighting_b),
        tuple(tally_b[index].n for index in shown) if weighting_b is not None else None,
        {reason: found.n for reason, found in missing.items()} if weighting_b is not None else None,
        weighting_b,
    )
    first = _distribution_over(concept, unit, categories, tally_a, shown, counts_a, weighting_a, current)
    return Comparison(first, side)


def _distribution_over(
    concept: Concept,
    unit: Entity,
    categories: Axis,
    tally: list[Tally],
    shown: list[int],
    counts: Mapping[Reading, Tally],
    weighting: Weighting | None,
    current: And | None,
) -> Distribution:
    """A distribution on an axis chosen elsewhere, which may hold bars that nobody on this side holds."""
    total = _sum(tally)
    bars = tuple(
        Bar(
            categories.categories[index],
            round(tally[index].weight),
            _percent(tally[index].weight, total.weight),
            drill(current, categories.categories[index].condition),
            _n(tally[index], weighting),
        )
        for index in shown
    )
    missing = _missing(counts)
    return Distribution(
        concept,
        unit,
        round(total.weight),
        bars,
        _estimates(missing),
        _median(concept, counts),
        _quartiles(concept, counts),
        _n(total, weighting),
        {reason: found.n for reason, found in missing.items()} if weighting is not None else None,
        weighting,
    )


def _crosstab_of(
    concept: Concept,
    by: Concept,
    unit: Entity,
    counts: Mapping[tuple[Reading, Reading], Tally],
    weighting: Weighting | None,
    current: And | None,
) -> Crosstab:
    rows, columns = _cross_axes(concept, by, counts)
    tally, missing = _cross_tally(rows, columns, counts)
    shown_rows, shown_columns = _cross_shown(rows, columns, tally)
    return _crosstab(unit, rows, columns, tally, missing, shown_rows, shown_columns, weighting, current)


def _cross_comparison(
    concept: Concept,
    by: Concept,
    unit: Entity,
    counts_a: Mapping[tuple[Reading, Reading], Tally],
    counts_b: Mapping[tuple[Reading, Reading], Tally],
    weighting_a: Weighting | None,
    weighting_b: Weighting | None,
    current: And | None,
) -> CrosstabComparison:
    rows, columns = _cross_axes(concept, by, _merged(counts_a, counts_b))
    tally_a, missing_a = _cross_tally(rows, columns, counts_a)
    tally_b, missing_b = _cross_tally(rows, columns, counts_b)
    merged = [
        [_plus(a, b) for a, b in zip(line_a, line_b, strict=True)]
        for line_a, line_b in zip(tally_a, tally_b, strict=True)
    ]
    shown_rows, shown_columns = _cross_shown(rows, columns, merged)
    row_totals = [_sum(tally_b[row]) for row in shown_rows]
    column_totals = [_sum(tally_b[row][column] for row in shown_rows) for column in shown_columns]
    weighted = weighting_b is not None
    total = _sum(row_totals)
    side = CrosstabSide(
        round(total.weight),
        tuple(
            tuple(
                SideCell(
                    round(tally_b[row][column].weight),
                    _percent(tally_b[row][column].weight, row_total.weight),
                    _n(tally_b[row][column], weighting_b),
                )
                for column in shown_columns
            )
            for row, row_total in zip(shown_rows, row_totals, strict=True)
        ),
        tuple(round(found.weight) for found in row_totals),
        tuple(round(found.weight) for found in column_totals),
        round(missing_b.weight),
        tuple(found.n for found in row_totals) if weighted else None,
        tuple(found.n for found in column_totals) if weighted else None,
        _n(total, weighting_b),
        missing_b.n if weighted else None,
        weighting_b,
    )
    a = _crosstab(unit, rows, columns, tally_a, missing_a, shown_rows, shown_columns, weighting_a, current)
    return CrosstabComparison(a, side)


def _tally(categories: Axis, counts: Mapping[Reading, Tally]) -> list[Tally]:
    """The observed units per category of `categories`."""
    tally = [NO_UNITS] * len(categories.categories)
    for reading, found in counts.items():
        if reading.missing is None:
            position = categories.position(reading)
            tally[position] = _plus(tally[position], found)
    return tally


def _cross_axes(concept: Concept, by: Concept, counts: Mapping[tuple[Reading, Reading], Tally]) -> tuple[Axis, Axis]:
    firsts: dict[Reading, Tally] = {}
    seconds: dict[Reading, Tally] = {}
    for (first, second), found in counts.items():
        firsts[first] = _plus(firsts.get(first, NO_UNITS), found)
        seconds[second] = _plus(seconds.get(second, NO_UNITS), found)
    return axis(concept, _units(_observed(concept, firsts))), axis(by, _units(_observed(by, seconds)))


def _cross_tally(
    rows: Axis, columns: Axis, counts: Mapping[tuple[Reading, Reading], Tally]
) -> tuple[list[list[Tally]], Tally]:
    """The units observed in both concepts per cell, and the units missing either value."""
    tally = [[NO_UNITS] * len(columns.categories) for _ in rows.categories]
    missing = NO_UNITS
    for (row, column), found in counts.items():
        if row.missing is not None or column.missing is not None:
            missing = _plus(missing, found)
            continue
        position = rows.position(row), columns.position(column)
        tally[position[0]][position[1]] = _plus(tally[position[0]][position[1]], found)
    return tally, missing


def _cross_shown(rows: Axis, columns: Axis, tally: list[list[Tally]]) -> tuple[list[int], list[int]]:
    shown_rows = _shown(rows, [_sum(line) for line in tally])
    shown_columns = _shown(columns, [_sum(line[index] for line in tally) for index in range(len(columns.categories))])
    return shown_rows, shown_columns


def _crosstab(
    unit: Entity,
    rows: Axis,
    columns: Axis,
    tally: list[list[Tally]],
    missing: Tally,
    shown_rows: list[int],
    shown_columns: list[int],
    weighting: Weighting | None,
    current: And | None,
) -> Crosstab:
    row_totals = [_sum(tally[row]) for row in shown_rows]
    column_totals = [_sum(tally[row][column] for row in shown_rows) for column in shown_columns]
    cells = tuple(
        tuple(
            Cell(
                round(tally[row][column].weight),
                _percent(tally[row][column].weight, row_total.weight),
                drill(current, rows.categories[row].condition, columns.categories[column].condition),
                _n(tally[row][column], weighting),
            )
            for column in shown_columns
        )
        for row, row_total in zip(shown_rows, row_totals, strict=True)
    )
    total = _sum(row_totals)
    return Crosstab(
        rows.concept,
        columns.concept,
        unit,
        tuple(rows.categories[row] for row in shown_rows),
        tuple(columns.categories[column] for column in shown_columns),
        cells,
        tuple(round(found.weight) for found in row_totals),
        tuple(round(found.weight) for found in column_totals),
        round(total.weight),
        round(missing.weight),
        tuple(found.n for found in row_totals) if weighting is not None else None,
        tuple(found.n for found in column_totals) if weighting is not None else None,
        _n(total, weighting),
        _n(missing, weighting),
        weighting,
    )


def _shown(categories: Axis, totals: list[Tally]) -> list[int]:
    """The indices of the categories to show: every bucket, and the states someone holds."""
    if categories.concept.kind is not Kind.CATEGORY:
        return list(range(len(totals)))
    return [index for index, found in enumerate(totals) if found.n]


def _observed(concept: Concept, readings: Mapping[Reading, Tally]) -> dict[float, Tally]:
    """The units and weight of each observed value of a number or money concept; empty for a category."""
    if concept.kind is Kind.CATEGORY:
        return {}
    found: dict[float, Tally] = {}
    for reading, tally in readings.items():
        if reading.missing is None and reading.value is not None:
            found[reading.value] = _plus(found.get(reading.value, NO_UNITS), tally)
    return found


def _units(values: Mapping[float, Tally]) -> dict[float, int]:
    """How many units hold each value: what buckets and quintile edges are chosen from, weighted or not."""
    return {value: found.n for value, found in values.items()}


def _merged[Key](first: Mapping[Key, Tally], second: Mapping[Key, Tally]) -> dict[Key, Tally]:
    """Both sides' counts added up, which is what the shared axis is built from."""
    merged = dict(first)
    for key, found in second.items():
        merged[key] = _plus(merged.get(key, NO_UNITS), found)
    return merged


def _median(concept: Concept, counts: Mapping[Reading, Tally]) -> float | None:
    return None if concept.kind is Kind.CATEGORY else median(_weights(_observed(concept, counts)))


def _quartiles(concept: Concept, counts: Mapping[Reading, Tally]) -> tuple[float, float] | None:
    values = _weights(_observed(concept, counts))
    if concept.kind is Kind.CATEGORY or not values:
        return None
    lower, upper = quantile(values, 0.25), quantile(values, 0.75)
    return (lower, upper) if lower is not None and upper is not None else None


def _weights(values: Mapping[float, Tally]) -> dict[float, float]:
    return {value: found.weight for value, found in values.items()}


def _missing(counts: Mapping[Reading, Tally]) -> dict[MissingReason, Tally]:
    found = {reason: NO_UNITS for reason in MissingReason}
    for reading, tally in counts.items():
        if reading.missing is not None:
            found[reading.missing] = _plus(found[reading.missing], tally)
    return {reason: tally for reason, tally in found.items() if tally.n}


def _estimates(missing: Mapping[MissingReason, Tally]) -> dict[MissingReason, int]:
    return {reason: round(found.weight) for reason, found in missing.items()}


def _exact[Key](counts: Mapping[Key, int]) -> dict[Key, Tally]:
    """Unweighted counts as tallies, each with the weight of one per unit."""
    return {key: Tally(count, float(count)) for key, count in counts.items()}


def _plus(first: Tally, second: Tally) -> Tally:
    return Tally(first.n + second.n, first.weight + second.weight)


def _sum(tallies: Iterable[Tally]) -> Tally:
    return reduce(_plus, tallies, NO_UNITS)


def _n(tally: Tally, weighting: Weighting | None) -> int | None:
    return tally.n if weighting is not None else None


def _percent(weight: float, total: float) -> float | None:
    return 100 * weight / total if total else None


def _range(concept: Concept, low: float | None, high: float | None) -> InRange:
    return InRange(concept.key, low, high, False, ViewWave())


def _range_key(low: float | None, high: float | None) -> str:
    """The bucket as filter range text, e.g. '0..<15' or '65..'."""
    lower = '' if low is None else _number(low)
    upper = '' if high is None else f'<{_number(high)}'
    return f'{lower}..{upper}'


def _number(value: float) -> str:
    return str(int(value)) if value.is_integer() else repr(value)
