"""Checks concept definitions against the survey's variable dictionary."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum

from .model import Concept, Kind, SourceVariable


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


def _concept_issues(concept: Concept, dictionary: dict[tuple[int, str, str], SourceVariable]) -> list[Issue]:
    issues: list[Issue] = []

    def error(wave: int | None, message: str) -> None:
        issues.append(Issue(Severity.ERROR, concept.key, wave, message))

    states = {state.key for state in concept.states}
    bound: set[int] = set()
    for binding in concept.bindings:
        for wave in binding.waves:
            if wave in bound:
                error(wave, 'wave is bound more than once')
            bound.add(wave)
        for code, state in sorted(binding.codes.items()):
            if state not in states:
                error(
                    None,
                    f'code {code} in the binding for waves {list(binding.waves)} maps to undefined state {state!r}',
                )
        for wave in binding.waves:
            for source in binding.sources:
                variable = dictionary.get((wave, source.module, source.column))
                if variable is None:
                    error(wave, f'{source.module}.{source.column} is not in the variable dictionary')
                    continue
                if concept.kind is not Kind.CATEGORY:
                    continue
                for code in sorted(variable.codes):
                    if code not in binding.missing and code not in binding.codes and code not in binding.dropped:
                        error(
                            wave,
                            f'{source.module}.{source.column} code {code} ({variable.codes[code]!r}) '
                            'is neither missing, mapped nor dropped',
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
