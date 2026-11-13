from __future__ import annotations

from ..domain.flags import WAVES, Flag, flag
from ..domain.index import FlagIndex, build_index
from .dtos import FlagCount, FlagPage, PersonFlag
from .ports import ConceptReadings


def load_index(readings: ConceptReadings, flags: tuple[Flag, ...]) -> FlagIndex:
    """Reads each flagged concept for everyone in every wave, then evaluates every flag."""
    concepts = dict.fromkeys(item.concept for item in flags)
    return build_index(
        flags, {concept: [value for wave in WAVES for value in readings.values(concept, wave)] for concept in concepts}
    )


def counts(index: FlagIndex, flags: tuple[Flag, ...], persons: frozenset[int] | None) -> tuple[FlagCount, ...]:
    return tuple(
        FlagCount(
            item.key,
            len(index.pairs[item.key]) if persons is None else len(persons.intersection(index.pairs[item.key])),
            len(index.checked[item.key] if persons is None else index.checked[item.key] & persons),
        )
        for item in flags
    )


def people(index: FlagIndex, key: str, persons: frozenset[int] | None, limit: int, offset: int) -> FlagPage:
    """Raises `UnknownFlag`."""
    flagged = index.pairs[flag(key).key]
    rows = [(pid, pairs) for pid, pairs in flagged.items() if persons is None or pid in persons]
    return FlagPage(len(rows), tuple(rows[offset : offset + limit]))


def person_flags(index: FlagIndex, flags: tuple[Flag, ...], pid: int) -> tuple[PersonFlag, ...]:
    return tuple(
        PersonFlag(item.key, item.concept, index.pairs[item.key][pid]) for item in flags if pid in index.pairs[item.key]
    )
