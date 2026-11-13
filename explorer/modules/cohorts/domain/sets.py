"""Set algebra over cohort members."""

from __future__ import annotations

from collections.abc import Sequence
from enum import StrEnum
from typing import assert_never


class SetOperation(StrEnum):
    UNION = 'union'
    INTERSECTION = 'intersection'
    DIFFERENCE = 'difference'  # A \ B


def combine(operation: SetOperation, a: Sequence[int], b: Sequence[int]) -> tuple[int, ...]:
    """The members of `a` and `b` combined by `operation`, ascending and unique."""
    first, second = set(a), set(b)
    match operation:
        case SetOperation.UNION:
            result = first | second
        case SetOperation.INTERSECTION:
            result = first & second
        case SetOperation.DIFFERENCE:
            result = first - second
        case _:
            assert_never(operation)
    return tuple(sorted(result))
