from __future__ import annotations

from dataclasses import dataclass

from ..domain.flags import Pair


@dataclass(frozen=True)
class FlagCount:
    key: str
    flagged: int  # people with an offending pair
    checked: int  # people with two or more comparable readings


@dataclass(frozen=True)
class FlagPage:
    total: int
    rows: tuple[tuple[int, tuple[Pair, ...]], ...]  # (pid, offending pairs), ascending pid


@dataclass(frozen=True)
class PersonFlag:
    key: str
    concept: str
    pairs: tuple[Pair, ...]
