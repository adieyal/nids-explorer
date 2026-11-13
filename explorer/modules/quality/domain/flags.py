"""The data-quality flag catalogue (ADR 0022): each flag is a temporal rule over one concept, written in phase 5's rule
style, with the pair test that evaluates it until phase 5's engine can.

Every pair of waves a < b is checked, not only adjacent ones; a gap is skipped, never bridged. A pair counts only when
both readings are values (and ranked, for a rank test); missing readings make the comparison unknown, which is not
flagged (ADR 0004).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from explorer.modules.concepts import ConceptValue, FrozenMap

WAVES = (1, 2, 3, 4)

type Pair = tuple[int, int]  # (wave a, wave b), a < b


class UnknownFlag(LookupError):
    """No flag has the requested key."""


@dataclass(frozen=True)
class RankDecrease:
    ranks: Mapping[str, int]  # state key -> rank; unlisted states are unranked


@dataclass(frozen=True)
class StateDiffers:
    pass


@dataclass(frozen=True)
class ValueDiffers:
    tolerance: float  # flags |b - a| > tolerance


type PairTest = RankDecrease | StateDiffers | ValueDiffers


@dataclass(frozen=True)
class Flag:
    key: str
    title: str
    description: str
    rule: str  # the rule text, shown verbatim
    concept: str  # the concept the test reads
    test: PairTest


_SCHOOL = ('no_schooling', 'grade_r', *(f'grade_{grade}' for grade in range(1, 13)))
_POST_SCHOOL = (
    ('certificate_with_matric', 'diploma_with_matric'),
    ('bachelors', 'bachelors_and_diploma'),
    ('honours',),
    ('higher_degree',),
)
# `highest_education` states in order; equal ranks are not a decrease. Vocational qualifications, `other` and
# `no_higher_education` are unranked, because their order relative to school grades is not defined.
EDUCATION_RANK: Mapping[str, int] = FrozenMap(
    {
        **{state: rank for rank, state in enumerate(_SCHOOL)},
        **{state: len(_SCHOOL) + rank for rank, states in enumerate(_POST_SCHOOL) for state in states},
    }
)

_EDUCATION_RULE = """\
concept education_rank = rank highest_education:
  no_schooling < grade_r < grade_1 < grade_2 < … < grade_12
  < {certificate_with_matric, diploma_with_matric}
  < {bachelors, bachelors_and_diploma} < honours < higher_degree
  -- unranked (never compared): ntc_1, ntc_2, ntc_3, certificate_without_matric,
  --   diploma_without_matric, other, no_higher_education

flag education_regressed "Education went down" = person where
  exists waves a < b: education_rank@a > education_rank@b"""

FLAGS: tuple[Flag, ...] = (
    Flag(
        'education_regressed',
        'Education went down',
        'A later wave records a lower level of education than an earlier one.',
        _EDUCATION_RULE,
        'highest_education',
        RankDecrease(EDUCATION_RANK),
    ),
    Flag(
        'reported_gender_changed',
        'Reported gender changed',
        "The questionnaire's reported gender differs between two waves.",
        'flag reported_gender_changed "Reported gender changed" = person where\n'
        '  exists waves a < b: reported_gender@a != reported_gender@b',
        'reported_gender',
        StateDiffers(),
    ),
    Flag(
        'birth_year_shifted',
        'Reported birth year moved by more than a year',
        "The questionnaire's reported birth year differs by more than one year between two waves.",
        'flag birth_year_shifted "Reported birth year moved by more than a year" = person where\n'
        '  exists waves a < b: abs(reported_birth_year@b - reported_birth_year@a) > 1',
        'reported_birth_year',
        ValueDiffers(1.0),
    ),
)


def flag(key: str) -> Flag:
    found = next((item for item in FLAGS if item.key == key), None)
    if found is None:
        raise UnknownFlag(key)
    return found


def comparable(test: PairTest, reading: ConceptValue | None) -> bool:
    """Whether the test can compare this reading: a value (not missing, not absent), and ranked for a rank test."""
    if reading is None or reading.missing_reason is not None:
        return False
    if isinstance(test, RankDecrease):
        return reading.state is not None and reading.state in test.ranks
    if isinstance(test, StateDiffers):
        return reading.state is not None
    return reading.value is not None


def offending_pairs(test: PairTest, readings: tuple[ConceptValue | None, ...]) -> tuple[Pair, ...]:
    """The wave pairs a < b whose readings the test flags; `readings` holds one per wave (None: no row)."""
    found: list[Pair] = []
    for first, earlier in enumerate(readings):
        if not comparable(test, earlier):
            continue
        for second in range(first + 1, len(readings)):
            later = readings[second]
            if comparable(test, later) and _offends(test, earlier, later):
                found.append((WAVES[first], WAVES[second]))
    return tuple(found)


def _offends(test: PairTest, earlier: ConceptValue | None, later: ConceptValue | None) -> bool:
    """Whether two comparable readings fail the test."""
    if earlier is None or later is None:
        return False
    if isinstance(test, ValueDiffers):
        return (
            earlier.value is not None and later.value is not None and abs(later.value - earlier.value) > test.tolerance
        )
    if earlier.state is None or later.state is None:
        return False
    if isinstance(test, RankDecrease):
        return test.ranks[earlier.state] > test.ranks[later.state]
    return earlier.state != later.state
