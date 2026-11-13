"""The overview's `c=` chart parameter: `<concept>` or `<concept>:by=<concept>` (a crosstab).

A mirror of `frontend/features/charts/params.ts`; both run `tests/fixtures/chart_syntax_cases.json`.
"""

from __future__ import annotations

from dataclasses import dataclass

SPLIT = 'by='


@dataclass(frozen=True)
class ChartSpec:
    concept: str
    by: str | None


def parse_chart(text: str) -> ChartSpec | None:
    """The chart's concepts, or None when `text` is in neither form."""
    concept, *rest = text.split(':')
    if not concept:
        return None
    if not rest:
        return ChartSpec(concept, None)
    if len(rest) == 1 and rest[0].startswith(SPLIT) and len(rest[0]) > len(SPLIT):
        return ChartSpec(concept, rest[0][len(SPLIT) :])
    return None


def format_chart(spec: ChartSpec) -> str:
    return f'{spec.concept}:{SPLIT}{spec.by}' if spec.by else spec.concept
