"""Attrition (ADR 0021): each cohort member's class in every wave after the baseline, from the raw `interview_outcome`
observation, and the retained-versus-attrited comparison at the baseline wave.

Rules, first that applies: no `person_wave` row is no evidence; a death state is deceased; then the outcome's class;
a row without an outcome is unrecorded. Classes are per wave, never "ever lost".
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum

from explorer.modules.concepts import Entity, Kind, MissingReason, Tally
from explorer.modules.distributions import Comparison
from explorer.modules.rules import FixedWave, InStates

from .observations import DEATH_CONCEPT, Observation, WaveCondition
from .weighting import Weighting


class AttritionClass(StrEnum):
    RETAINED = 'retained'
    ATTRITED = 'attrited'
    NOT_FOLLOWED = 'not_followed'
    DECEASED = 'deceased'
    NO_EVIDENCE = 'no_evidence'
    UNRECORDED = 'unrecorded'


CLASS_ORDER = (
    AttritionClass.RETAINED,
    AttritionClass.ATTRITED,
    AttritionClass.NOT_FOLLOWED,
    AttritionClass.DECEASED,
    AttritionClass.NO_EVIDENCE,
    AttritionClass.UNRECORDED,
)
# `interview_outcome` states, in the concept's order, to their class.
OUTCOME_CLASSES: Mapping[str, AttritionClass] = {
    'interviewed': AttritionClass.RETAINED,
    'refused_not_available': AttritionClass.ATTRITED,
    'household_non_response': AttritionClass.ATTRITED,
    'not_located': AttritionClass.ATTRITED,
    'not_tracked': AttritionClass.NOT_FOLLOWED,
    'household_deceased': AttritionClass.DECEASED,
    'moved_outside_sa': AttritionClass.ATTRITED,
    'deceased_this_wave': AttritionClass.DECEASED,
    'deceased_prior_wave': AttritionClass.DECEASED,
    'not_co_resident': AttritionClass.NOT_FOLLOWED,
}
DEFAULT_BASELINE_CONCEPTS = ('age', 'gender', 'race', 'highest_education', 'employment_status', 'household_income')
MAX_BASELINE_CONCEPTS = 12


@dataclass(frozen=True)
class AttritionWave:
    wave: int
    counts: tuple[Tally, ...]  # CLASS_ORDER


@dataclass(frozen=True)
class BaselineRow:
    key: str
    label: str
    retained: Tally
    attrited: Tally
    rate: float | None  # 100 * attrited.weight / (retained + attrited).weight


@dataclass(frozen=True)
class BaselineComparison:
    concept: str
    unit: Entity  # the compare's unit: households when the concept describes households
    rows: tuple[BaselineRow, ...]  # the shared axis of the compare, in its order
    missing: tuple[Tally, Tally]  # (retained, attrited) units missing the concept at baseline
    medians: tuple[float | None, float | None] | None  # numbers only


@dataclass(frozen=True)
class Attrition:
    baseline_wave: int
    at: int
    size: Tally
    waves: tuple[AttritionWave, ...]  # every wave after the baseline
    rate: float | None  # overall, at `at`
    comparisons: tuple[BaselineComparison, ...]
    # Weighted only (None otherwise): how the cohort was weighted. Every tally then holds the people behind each
    # estimate (`n`) and their weight sum (`weight`).
    weighting: Weighting | None = None


def attrition_class(observation: Observation) -> AttritionClass:
    if not observation.evidence:
        return AttritionClass.NO_EVIDENCE
    if observation.deceased:
        return AttritionClass.DECEASED
    if observation.missing is not None:
        return AttritionClass.UNRECORDED
    if observation.state is None or observation.state not in OUTCOME_CLASSES:
        raise ValueError(f'{observation!r} holds no {DEATH_CONCEPT} state')
    return OUTCOME_CLASSES[observation.state]


def class_states(cls: AttritionClass) -> tuple[str, ...]:
    """The outcome states of a class, in the concept's order; none for no evidence and unrecorded."""
    return tuple(state for state, found in OUTCOME_CLASSES.items() if found is cls)


def class_condition(wave: int, cls: AttritionClass) -> WaveCondition:
    """The observations in `wave` that `attrition_class` puts in `cls`."""
    if cls is AttritionClass.NO_EVIDENCE:
        return WaveCondition(wave, False, None, None)
    if cls is AttritionClass.DECEASED:
        return WaveCondition(wave, True, True, None)
    if cls is AttritionClass.UNRECORDED:
        return WaveCondition(wave, True, False, frozenset(('missing', reason) for reason in MissingReason))
    return WaveCondition(wave, True, False, frozenset(('state', state) for state in class_states(cls)))


def class_filter(wave: int, cls: AttritionClass) -> InStates | None:
    """The filter selecting the class in `wave`, for the classes a predicate over outcomes can express."""
    if cls in (AttritionClass.NO_EVIDENCE, AttritionClass.UNRECORDED):
        return None
    return InStates(DEATH_CONCEPT, class_states(cls), FixedWave(wave))


def attrition_rate(retained: Tally, attrited: Tally) -> float | None:
    total = retained.weight + attrited.weight
    return 100 * attrited.weight / total if total else None


def attrition_waves(
    paths: Mapping[tuple[Observation, ...], int | Tally], waves: tuple[int, ...], baseline_wave: int
) -> tuple[AttritionWave, ...]:
    """Each wave after the baseline, with how many members are in each class; `paths` holds one observation per wave
    of `waves`, with how many members share it (a count, or a `Tally` of their number and weight)."""
    later = [position for position, wave in enumerate(waves) if wave > baseline_wave]
    counts = {position: dict.fromkeys(CLASS_ORDER, Tally(0, 0.0)) for position in later}
    for observations, shared in paths.items():
        found = _tally(shared) if isinstance(shared, int) else shared
        for position in later:
            cls = attrition_class(observations[position])
            held = counts[position][cls]
            counts[position][cls] = Tally(held.n + found.n, held.weight + found.weight)
    return tuple(
        AttritionWave(waves[position], tuple(counts[position][cls] for cls in CLASS_ORDER)) for position in later
    )


def baseline_comparison(comparison: Comparison) -> BaselineComparison:
    """The retained (side A) and attrited (side B) members' baseline distribution as rates per state or bucket. A
    weighted comparison's counts are estimates with the units behind them in `n`; its tallies hold both."""
    retained, attrited = comparison.a, comparison.b
    weighted = retained.weighting is not None
    attrited_n = attrited.counts_n if attrited.counts_n is not None else attrited.counts
    return BaselineComparison(
        retained.concept.key,
        retained.unit,
        tuple(
            _row(
                bar.category.key,
                bar.category.label,
                _tally(bar.count, bar.n if weighted else None),
                _tally(count, n if weighted else None),
            )
            for bar, count, n in zip(retained.bars, attrited.counts, attrited_n, strict=True)
        ),
        (_missing(retained.missing, retained.missing_n), _missing(attrited.missing, attrited.missing_n)),
        None if retained.concept.kind is Kind.CATEGORY else (retained.median, attrited.median),
    )


def _missing(missing: Mapping[MissingReason, int], found: Mapping[MissingReason, int] | None) -> Tally:
    return _tally(sum(missing.values()), None if found is None else sum(found.values()))


def _row(key: str, label: str, retained: Tally, attrited: Tally) -> BaselineRow:
    return BaselineRow(key, label, retained, attrited, attrition_rate(retained, attrited))


def _tally(count: int, n: int | None = None) -> Tally:
    """An unweighted tally, or, with `n`, an estimate of `count` from `n` units."""
    return Tally(count if n is None else n, float(count))
