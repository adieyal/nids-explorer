"""Domain cards: one concept's value for a person in a wave, worded for display beside its comparison group."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from explorer.modules.concepts import Concept, Entity, Kind, Source, SurveyModule
from explorer.modules.distributions import NumericPosition, SamplePosition

POPULATIONS = {
    SurveyModule.HOUSEHOLD_DERIVED: 'households',
    SurveyModule.HOUSEHOLD_QUESTIONNAIRE: 'household questionnaire records',
    SurveyModule.ADULT: 'adult questionnaire respondents',
    SurveyModule.CHILD: 'child questionnaire respondents',
    SurveyModule.PROXY: 'proxy questionnaire respondents',
    SurveyModule.LINK: 'link-file records',
    SurveyModule.INDIVIDUAL_DERIVED: 'individual-derived records',
}
UNUSABLE = (
    'The current value is missing, inapplicable or outside this '
    'indicator\N{RIGHT SINGLE QUOTATION MARK}s usable source values. It is not ranked.'
)


@dataclass(frozen=True)
class CategoryBar:
    label: str
    count: int
    percent: float
    current: bool


@dataclass(frozen=True)
class ConceptCard:
    """`source` is the source read for the person, or None when the wave does not collect the concept."""

    concept: str
    source: Source | None
    value: str
    raw: str
    available: bool
    population: str
    total: int
    excluded: int
    numeric: NumericPosition | None
    categories: tuple[CategoryBar, ...]
    same_percent: float | None
    median_display: str
    explanation: str


def not_collected_card(concept: Concept, wave: int) -> ConceptCard:
    return ConceptCard(
        concept.key,
        None,
        f'Not collected in wave {wave}',
        '',
        False,
        '',
        0,
        0,
        None,
        (),
        None,
        '',
        'This indicator is absent from the downloaded release for this wave.',
    )


def removed_card(key: str) -> ConceptCard:
    """A user domain may name a concept that no longer exists (dropped from the curated file or the release)."""
    return ConceptCard(
        key, None, 'Concept removed', '', False, '', 0, 0, None, (), None, '', f'This concept no longer exists ({key}).'
    )


def concept_card(
    concept: Concept,
    wave: int,
    position: SamplePosition,
    labels: Mapping[int, str],
    household_selected: bool,
    cohort_name: str | None,
) -> ConceptCard:
    """`labels` are the source's dictionary code labels in `wave`; `household_selected` says whether a household
    was chosen for household concepts."""
    record = position.current
    unselected = concept.entity is Entity.HOUSEHOLD and not household_selected
    raw = record.value if record is not None else None
    usable = record is not None and record.missing_reason is None
    if record is None:
        shown = 'No household selected' if unselected else 'No source record'
        explanation = (
            'No unambiguous household selected.'
            if unselected
            else 'No record in this source module for this person and wave.'
        )
    else:
        shown = (
            format_number(raw, concept.kind) if usable and concept.kind is not Kind.CATEGORY else display(raw, labels)
        )
        explanation = '' if usable else UNUSABLE
    population = f'Wave {wave} · {POPULATIONS[position.source.module]} with usable values'
    if cohort_name:
        population = f'Saved cohort “{cohort_name}” · ' + population
    bars = tuple(
        CategoryBar(
            display(share.value, labels) if share.value is not None else 'Other responses',
            share.count,
            share.percent,
            share.current,
        )
        for share in position.categories
    )
    median = position.numeric.median if position.numeric is not None else None
    return ConceptCard(
        concept.key,
        position.source,
        shown,
        display(raw, {}),
        usable,
        population,
        position.total,
        position.excluded,
        position.numeric,
        bars,
        position.same_percent,
        format_number(median, concept.kind) if position.numeric is not None else '',
        explanation,
    )


def display(value: float | None, labels: Mapping[int, str]) -> str:
    """A source value as its code label, or as the number itself."""
    if value is None:
        return 'Not recorded'
    if float(value).is_integer():
        return labels.get(int(value), str(int(value)))
    return str(value)


def format_number(value: float | None, kind: Kind) -> str:
    if value is None:
        return 'Not recorded'
    if kind is Kind.MONEY:
        return f'R{value:,.2f}' if value >= 0 else f'\N{MINUS SIGN}R{abs(value):,.2f}'
    return f'{value:,.0f}' if value.is_integer() else f'{value:,.2f}'
