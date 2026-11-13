"""Checks a predicate against the concepts it names; user mistakes are reported, never raised."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import assert_never

from explorer.modules.language import (
    WAVES,
    And,
    Compare,
    Every,
    Exists,
    FixedWave,
    InRange,
    InStates,
    IsMissing,
    Not,
    ObservedWave,
    Or,
    Predicate,
    ViewWave,
    WaveRef,
    WaveVar,
    conditions,
    format_number,
)

MAX_CONDITIONS = 64


@dataclass(frozen=True)
class ConceptTerms:
    """What validation needs to know about a concept, kept free of the concept module's binding details."""

    key: str
    categorical: bool
    states: frozenset[str]
    waves: frozenset[int]


@dataclass(frozen=True)
class Issue:
    concept: str | None
    message: str


@dataclass(frozen=True)
class ValidationReport:
    errors: tuple[Issue, ...]
    warnings: tuple[Issue, ...]


def validate(
    predicate: Predicate, concepts: Mapping[str, ConceptTerms], missing_reasons: frozenset[str]
) -> ValidationReport:
    """`concepts` holds every known concept the predicate names; a key absent from it is an unknown concept."""
    errors: list[Issue] = []
    warnings: list[Issue] = []

    def visit(node: Predicate) -> None:
        match node:
            case And(children):
                if not children:
                    errors.append(Issue(None, 'an AND needs at least one condition'))
                for child in children:
                    visit(child)
                return
            case Or(children):
                if not children:
                    errors.append(Issue(None, 'an OR needs at least one condition'))
                for child in children:
                    visit(child)
                return
            case Not(child):
                visit(child)
                return
            case InStates(key, states, at):
                terms = _terms(key, at, concepts, errors, warnings)
                if terms is None:
                    return
                if not terms.categorical:
                    errors.append(Issue(key, f'{key} is not a category concept; filter it by range'))
                    return
                for state in states:
                    if state not in terms.states:
                        errors.append(Issue(key, f'{key} has no state {state!r}'))
            case InRange(key, minimum, maximum, _, at):
                if minimum is not None and maximum is not None and minimum > maximum:
                    errors.append(
                        Issue(
                            key,
                            f'{key} range minimum {format_number(minimum)} is above maximum {format_number(maximum)}',
                        )
                    )
                terms = _terms(key, at, concepts, errors, warnings)
                if terms is not None and terms.categorical:
                    errors.append(Issue(key, f'{key} is a category concept; filter it by states'))
            case IsMissing(key, reasons, at):
                for reason in reasons:
                    if reason not in missing_reasons:
                        errors.append(Issue(key, f'{reason!r} is not a missing reason'))
                _terms(key, at, concepts, errors, warnings)
            case Compare() | Exists() | Every():
                raise NotImplementedError('checks for temporal rules and comparisons are phase 5 P5-3')
            case _:
                assert_never(node)

    if sum(1 for _ in conditions(predicate)) > MAX_CONDITIONS:
        errors.append(Issue(None, f'a rule may hold at most {MAX_CONDITIONS} conditions'))
    visit(predicate)
    return ValidationReport(tuple(errors), tuple(warnings))


def _terms(
    key: str,
    at: WaveRef,
    concepts: Mapping[str, ConceptTerms],
    errors: list[Issue],
    warnings: list[Issue],
) -> ConceptTerms | None:
    """Check the wave reference and look the concept up, recording any issue."""
    match at:
        case ViewWave():
            wave = None
        case FixedWave(number):
            wave = number
            if number not in WAVES:
                errors.append(Issue(key, f'wave {number} does not exist; waves run {WAVES[0]} to {WAVES[-1]}'))
        case WaveVar() | ObservedWave():
            raise NotImplementedError('checks for wave variables and observed waves are phase 5 P5-3')
        case _:
            assert_never(at)
    terms = concepts.get(key)
    if terms is None:
        errors.append(Issue(key, f'no concept is called {key!r}'))
        return None
    if wave in WAVES and wave not in terms.waves:
        warnings.append(Issue(key, f'{key} is not collected in wave {wave}, so every value there is missing'))
    return terms
