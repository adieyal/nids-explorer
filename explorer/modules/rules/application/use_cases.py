from __future__ import annotations

from collections.abc import Callable
from time import perf_counter

from explorer.modules.concepts import ConceptInvalid, ConceptNotFound, ValuePlan
from explorer.modules.language import (
    WAVES,
    And,
    ConceptTerms,
    Issue,
    ParsedRule,
    Predicate,
    RuleSyntaxError,
    Span,
    ValidationReport,
    check,
    concepts_read,
    format_filters,
    format_readable,
    ground,
    parse_rule,
    readings,
)

from .dtos import Diagnostic, RuleCheck
from .errors import RuleTimeout
from .ports import ConceptLookup, PeopleMatcher

CHECK_TIMEOUT = 5.0
"""Seconds the live rule check may spend counting."""

SELECTION_TIMEOUT = 30.0
"""Seconds cohort resolution and page scope may spend selecting people."""

type Select = Callable[[Predicate | None, int, float], tuple[int, ...]]
"""`matching_people` with the concept lookup and people matcher bound, as the facade caches it."""


def validate_predicate(concepts: ConceptLookup, predicate: Predicate) -> ValidationReport:
    """A derived concept whose definition no longer checks is an error on the rule (docs/design/phase5.md §5.6)."""
    known: dict[str, ConceptTerms] = {}
    invalid: dict[str, Issue] = {}
    for key in sorted(concepts_read(predicate)):
        try:
            known[key] = _terms(concepts, key)
        except ConceptNotFound:
            continue
        except ConceptInvalid as error:
            invalid[key] = Issue(key, str(error))
    report = check(predicate, known, concepts.missing_reasons())
    if not invalid:
        return report
    errors = (*invalid.values(), *(issue for issue in report.errors if issue.concept not in invalid))
    return ValidationReport(errors, report.warnings)


def matching_people(
    concepts: ConceptLookup, people: PeopleMatcher, predicate: Predicate | None, view_wave: int, timeout: float
) -> tuple[int, ...]:
    """Raises `ValueError` for a wave that does not exist or a predicate with validation errors, and `RuleTimeout`
    when selecting takes longer than `timeout` seconds."""
    _wave(view_wave)
    if predicate is None:
        return people.matching_people(None, view_wave, {}, timeout)
    report = validate_predicate(concepts, predicate)
    if report.errors:
        raise ValueError('; '.join(issue.message for issue in report.errors))
    return people.matching_people(
        ground(predicate, view_wave), view_wave, _plans(concepts, predicate, view_wave), timeout
    )


def check_rule(
    concepts: ConceptLookup,
    people: PeopleMatcher,
    select: Select,
    text: str,
    view_wave: int,
    *,
    count: bool,
    sql: bool,
    within: frozenset[int] | None,
) -> RuleCheck:
    """Parse, validate, write back and (when asked) count and explain a rule text; mistakes in the text are reported,
    never raised. Raises `ValueError` for a wave that does not exist."""
    _wave(view_wave)
    try:
        parsed = parse_rule(text)
    except RuleSyntaxError as error:
        diagnostic = Diagnostic(error.message, None, Span(error.start, error.end))
        return RuleCheck(None, None, None, (diagnostic,), (), None, None, None, None)
    report = validate_predicate(concepts, parsed.predicate)
    warnings = tuple(_diagnostic(issue, parsed) for issue in report.warnings)
    if report.errors:
        errors = tuple(_diagnostic(issue, parsed) for issue in report.errors)
        return RuleCheck(None, None, None, errors, warnings, None, None, None, None)
    predicate = parsed.predicate
    filters = format_filters(predicate if isinstance(predicate, And) else And((predicate,)))
    statement = None
    if sql:
        statement = people.explain(ground(predicate, view_wave), view_wave, _plans(concepts, predicate, view_wave))
    matched: int | None = None
    population: int | None = None
    elapsed_ms: int | None = None
    timeouts: tuple[Diagnostic, ...] = ()
    if count:
        started = perf_counter()
        try:
            population = _within(select(None, view_wave, CHECK_TIMEOUT), within)
            matched = _within(select(predicate, view_wave, CHECK_TIMEOUT), within)
        except RuleTimeout:
            message = f'counting stopped after {CHECK_TIMEOUT:g} s; simplify the rule or save it as a cohort'
            timeouts = (Diagnostic(message, None, None),)
        elapsed_ms = round((perf_counter() - started) * 1000)
    return RuleCheck(
        predicate, filters, format_readable(predicate), timeouts, warnings, matched, population, statement, elapsed_ms
    )


def _wave(view_wave: int) -> None:
    if view_wave not in WAVES:
        raise ValueError(f'wave {view_wave} does not exist; waves run {WAVES[0]} to {WAVES[-1]}')


def _plans(concepts: ConceptLookup, predicate: Predicate, view_wave: int) -> dict[tuple[str, int], ValuePlan]:
    """A plan per `(concept, wave)`: a relative reading of a concept uses the same plan as the person's reading."""
    return {(key, wave): concepts.plan(key, wave) for key, wave, *_ in readings(predicate, view_wave)}


def _within(people: tuple[int, ...], within: frozenset[int] | None) -> int:
    return len(people) if within is None else len(within.intersection(people))


def _diagnostic(issue: Issue, parsed: ParsedRule) -> Diagnostic:
    return Diagnostic(issue.message, issue.concept, None if issue.path is None else parsed.spans.get(issue.path))


def _terms(concepts: ConceptLookup, key: str) -> ConceptTerms:
    concept = concepts.get_concept(key)
    return ConceptTerms(
        key=concept.key,
        kind=concept.kind,
        entity=concept.entity,
        unit=concept.unit,
        states=frozenset(state.key for state in concept.states),
        waves=frozenset(concepts.bound_waves(key)),
    )
