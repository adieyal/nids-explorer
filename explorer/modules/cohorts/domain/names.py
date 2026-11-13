"""Cohort names: trimmed, 1 to 80 characters."""

from __future__ import annotations

MAX_NAME = 80


class InvalidName(ValueError):
    """The name is empty or too long once trimmed."""


def cohort_name(text: str) -> str:
    """`text` without surrounding spaces; raises `InvalidName` if that is empty or longer than 80 characters."""
    name = text.strip()
    if not 1 <= len(name) <= MAX_NAME:
        raise InvalidName(f'Use a cohort name between 1 and {MAX_NAME} characters.')
    return name


def same_name(first: str, second: str) -> bool:
    """Cohort names are unique ignoring case."""
    return first.casefold() == second.casefold()
