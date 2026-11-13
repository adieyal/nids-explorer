"""The overview's `c=` chart parameter.

`<concept>` (one wave's distribution), `<concept>:waves` (the concept across the four waves),
`<concept>:by=<concept>` (a crosstab) or `<concept>:by=<concept>:pct=row|col|total` (a crosstab with its percentage
basis; row by default). A mirror of `frontend/features/charts/params.ts`; both run
`tests/fixtures/chart_syntax_cases.json`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

SPLIT = 'by='
WAVES = 'waves'
BASIS = 'pct='
Basis = Literal['row', 'col', 'total']
BASES: tuple[Basis, ...] = ('row', 'col', 'total')


@dataclass(frozen=True)
class ChartSpec:
    concept: str
    by: str | None
    waves: bool = False
    pct: Basis | None = None


def _basis(text: str) -> Basis | None:
    if not text.startswith(BASIS):
        return None
    return next((basis for basis in BASES if basis == text[len(BASIS) :]), None)


def parse_chart(text: str) -> ChartSpec | None:
    """The chart's parts, or None when `text` is in none of the forms."""
    concept, *rest = text.split(':')
    if not concept:
        return None
    if not rest:
        return ChartSpec(concept, None)
    if rest == [WAVES]:
        return ChartSpec(concept, None, waves=True)
    split, *options = rest
    if not split.startswith(SPLIT) or len(split) == len(SPLIT) or len(options) > 1:
        return None
    if not options:
        return ChartSpec(concept, split[len(SPLIT) :])
    basis = _basis(options[0])
    return ChartSpec(concept, split[len(SPLIT) :], pct=basis) if basis else None


def format_chart(spec: ChartSpec) -> str:
    if spec.waves:
        return f'{spec.concept}:{WAVES}'
    if not spec.by:
        return spec.concept
    return f'{spec.concept}:{SPLIT}{spec.by}' + (f':{BASIS}{spec.pct}' if spec.pct else '')
