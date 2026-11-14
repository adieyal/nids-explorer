"""Domain cards: one concept's value for a person in a wave, worded for display beside its comparison group."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from explorer.modules.concepts import Concept, Entity, Kind, Source, SurveyModule
from explorer.modules.distributions import NumericPosition, SamplePosition, Weighting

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
    """`source` is the source read for the person, or None when the wave does not collect the concept. `value` is the
    number itself for a usable number or money concept, and text otherwise."""

    concept: str
    source: Source | None
    value: str | float
    raw: str
    available: bool
    population: str
    total: int
    excluded: int
    numeric: NumericPosition | None
    categories: tuple[CategoryBar, ...]
    same_percent: float | None
    explanation: str
    # Weighted only: the units behind `total`, and how the group was weighted (docs/design/phase7.md §2.5).
    n: int | None = None
    weighting: Weighting | None = None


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
        'This indicator is absent from the downloaded release for this wave.',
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
    labelled = {state.key: state.label for state in concept.states}
    # A derived or relation category has no codes: its record and bars are states.
    stateful = concept.definition is not None or concept.relation is not None
    state = record.state if record is not None and usable and stateful else None
    shown: str | float
    if record is None:
        shown = 'No household selected' if unselected else 'No source record'
        explanation = (
            'No unambiguous household selected.'
            if unselected
            else 'No record in this source module for this person and wave.'
        )
    else:
        shown = (
            labelled[state]
            if state is not None
            else raw
            if raw is not None and usable and concept.kind is not Kind.CATEGORY
            else display(raw, labels)
        )
        explanation = '' if usable else UNUSABLE
    who = 'people' if position.source is None else POPULATIONS[position.source.module]
    population = f'Wave {wave} · {who} with usable values'
    if cohort_name:
        population = f'Saved cohort “{cohort_name}” · ' + population
    bars = tuple(
        CategoryBar(
            'Other responses'
            if share.value is None
            else labelled[share.value]
            if isinstance(share.value, str)
            else display(share.value, labels),
            share.count,
            share.percent,
            share.current,
        )
        for share in position.categories
    )
    return ConceptCard(
        concept.key,
        position.source,
        shown,
        state if state is not None else display(raw, {}),
        usable,
        population,
        position.total,
        position.excluded,
        position.numeric,
        bars,
        position.same_percent,
        explanation,
        position.n,
        position.weighting,
    )


def display(value: float | None, labels: Mapping[int, str]) -> str:
    """A source value as its code label, or as the number itself."""
    if value is None:
        return 'Not recorded'
    if float(value).is_integer():
        return labels.get(int(value), str(int(value)))
    return str(value)
