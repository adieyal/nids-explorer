"""Checks concept definitions against the survey's variable dictionary."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from .model import Concept, Entity, Kind, SourceVariable, SurveyModule


class Severity(StrEnum):
    ERROR = 'error'
    WARNING = 'warning'


@dataclass(frozen=True)
class Issue:
    severity: Severity
    concept: str
    wave: int | None
    message: str


def validate(concepts: Iterable[Concept], variables: Iterable[SourceVariable]) -> tuple[Issue, ...]:
    dictionary = {(variable.wave, variable.module, variable.column): variable for variable in variables}
    issues: list[Issue] = []
    seen: set[str] = set()
    for concept in concepts:
        if concept.key in seen:
            issues.append(Issue(Severity.ERROR, concept.key, None, 'concept key is defined more than once'))
        seen.add(concept.key)
        issues.extend(_concept_issues(concept, dictionary))
    return tuple(issues)


def _concept_issues(concept: Concept, dictionary: dict[tuple[int, SurveyModule, str], SourceVariable]) -> list[Issue]:
    issues: list[Issue] = []

    def error(wave: int | None, message: str) -> None:
        issues.append(Issue(Severity.ERROR, concept.key, wave, message))

    if concept.buckets and concept.kind is Kind.CATEGORY:
        error(None, 'only number and money concepts have buckets')
    if any(low >= high for low, high in zip(concept.buckets, concept.buckets[1:], strict=False)):
        error(None, f'bucket edges {list(concept.buckets)} are not strictly increasing')
    if concept.relation is not None and concept.entity is not Entity.PERSON:
        error(None, 'a relation concept is a person concept')
    states = {state.key for state in concept.states}
    bound: set[int] = set()
    for binding in concept.bindings:
        waves = list(binding.waves)
        for wave in binding.waves:
            if wave in bound:
                error(wave, 'wave is bound more than once')
            bound.add(wave)
        if binding.minimum is not None and binding.maximum is not None and binding.minimum > binding.maximum:
            error(None, f'the binding for waves {waves} has min {binding.minimum} above max {binding.maximum}')
        for position, source in enumerate(binding.sources):
            name = f'{source.module}.{source.column}'
            if source.skip_null:
                following = binding.sources[position + 1 : position + 2]
                if not following:
                    error(None, f'{name} skips NULL, but no source follows it')
                elif following[0].module is not source.module:
                    error(
                        None,
                        f'{name} skips NULL, but the next source reads {following[0].module}, not {source.module}',
                    )
            if source.module.entity is not concept.entity:
                error(
                    None, f'{name} holds {source.module.entity} records, but the concept is a {concept.entity} concept'
                )
            for code, state in sorted(source.codes.items()):
                if state not in states:
                    error(
                        None, f'{name} code {code} in the binding for waves {waves} maps to undefined state {state!r}'
                    )
            for wave in binding.waves:
                variable = dictionary.get((wave, source.module, source.column))
                if variable is None:
                    error(wave, f'{name} is not in the variable dictionary')
                    continue
                if concept.kind is not Kind.CATEGORY:
                    continue
                for code in sorted(source.codes):
                    if code not in variable.codes:
                        error(wave, f'{name} maps code {code}, which the dictionary does not label')
                for code in sorted(variable.codes):
                    if code not in source.missing and code not in source.codes and code not in source.dropped:
                        error(
                            wave,
                            f'{name} code {code} ({variable.codes[code]!r}) is neither missing, mapped nor dropped',
                        )
    columns = {(source.module, source.column) for binding in concept.bindings for source in binding.sources}
    for wave, module, column in sorted(dictionary):
        if (module, column) in columns and wave not in bound:
            issues.append(
                Issue(
                    Severity.WARNING,
                    concept.key,
                    wave,
                    f'{module}.{column} exists in wave {wave}, which the concept does not bind',
                )
            )
    return issues
