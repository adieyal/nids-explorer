"""Every flag evaluated for everyone once: the offending pairs per flagged person, and who could be checked."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from explorer.modules.concepts import ConceptValue

from .flags import WAVES, Flag, Pair, comparable, offending_pairs


@dataclass(frozen=True)
class FlagIndex:
    pairs: Mapping[str, Mapping[int, tuple[Pair, ...]]]  # flag key -> flagged pid -> offending pairs
    checked: Mapping[str, frozenset[int]]  # flag key -> the people with two or more comparable readings


def build_index(flags: tuple[Flag, ...], readings: Mapping[str, Iterable[ConceptValue]]) -> FlagIndex:
    """`readings` holds, per concept a flag reads, its values in every wave for everyone."""
    by_person: dict[str, dict[int, list[ConceptValue | None]]] = {}
    for concept, values in readings.items():
        people = by_person.setdefault(concept, {})
        for value in values:
            people.setdefault(value.id, [None] * len(WAVES))[WAVES.index(value.wave)] = value
    pairs: dict[str, dict[int, tuple[Pair, ...]]] = {}
    checked: dict[str, frozenset[int]] = {}
    for item in flags:
        flagged: dict[int, tuple[Pair, ...]] = {}
        comparable_people: set[int] = set()
        for pid, waves in by_person.get(item.concept, {}).items():
            row = tuple(waves)
            if sum(comparable(item.test, reading) for reading in row) < 2:
                continue
            comparable_people.add(pid)
            found = offending_pairs(item.test, row)
            if found:
                flagged[pid] = found
        pairs[item.key] = dict(sorted(flagged.items()))
        checked[item.key] = frozenset(comparable_people)
    return FlagIndex(pairs, checked)
