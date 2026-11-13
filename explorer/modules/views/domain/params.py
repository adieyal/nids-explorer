"""A saved view's page and its view parameters, checked for shape (concepts are checked by the application)."""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum

from .charts import ChartSpec, parse_chart

type Param = tuple[str, str]

WAVE = 'wave'
CHART = 'c'
MAX_CHARTS = 12
MAX_NAME = 80


class ViewPage(StrEnum):
    OVERVIEW = 'overview'
    TRANSITIONS = 'transitions'  # reserved: phase 3 defines its view keys


# `cohort`, `vs`, `f`, `page` and `view` are never view keys: a view applies to any cohort and filters.
VIEW_KEYS: Mapping[ViewPage, frozenset[str]] = {ViewPage.OVERVIEW: frozenset({WAVE, CHART})}


class InvalidName(ValueError):
    """The name is empty or too long once trimmed."""


def view_name(text: str) -> str:
    """`text` without surrounding spaces; raises `InvalidName` if that is empty or longer than 80 characters."""
    name = text.strip()
    if not 1 <= len(name) <= MAX_NAME:
        raise InvalidName(f'Use a view name between 1 and {MAX_NAME} characters.')
    return name


def same_name(first: str, second: str) -> bool:
    """View names are unique ignoring case."""
    return first.casefold() == second.casefold()


def param_problems(page: ViewPage, params: tuple[Param, ...]) -> tuple[str, ...]:
    """What is wrong with `params` as `page`'s view parameters, ignoring whether the concepts exist."""
    keys = VIEW_KEYS.get(page)
    if keys is None:
        return (f'The {page} page has no saved views yet.',)
    unknown = dict.fromkeys(key for key, _ in params if key not in keys)
    problems = [f'{key!r} is not a view parameter of the {page} page.' for key in unknown]
    waves = [value for key, value in params if key == WAVE]
    if len(waves) > 1:
        problems.append('A view holds at most one wave.')
    problems.extend(
        f'Choose a wave from 1 to 4, not {value!r}.' for value in waves if value not in ('1', '2', '3', '4')
    )
    charts = [value for key, value in params if key == CHART]
    if len(charts) > MAX_CHARTS:
        problems.append(f'A view holds at most {MAX_CHARTS} charts.')
    if '' in charts and len(charts) > 1:
        problems.append('An empty chart means no charts, so it must be the only one.')
    problems.extend(f'{value!r} is not a chart.' for value in charts if value and parse_chart(value) is None)
    return tuple(problems)


def chart_specs(params: tuple[Param, ...]) -> tuple[ChartSpec, ...]:
    """The charts among `params` that parse."""
    specs = (parse_chart(value) for key, value in params if key == CHART and value)
    return tuple(spec for spec in specs if spec is not None)
