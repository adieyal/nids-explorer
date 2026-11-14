"""Match classes and the sort key that rank text candidates within a group (docs/design/phase7.md §1.2)."""

from __future__ import annotations

from collections.abc import Iterable
from enum import IntEnum
from functools import lru_cache
import re

# A query is normalised once per candidate field; the fields (about 7,000 column names and labels) are fixed, so their
# normalised forms stay cached between requests.
_CACHE_SIZE = 32_768
_BREAKS = re.compile(r'[\W_]+')


class MatchClass(IntEnum):
    EXACT = 0  # normalised text equals the query
    PREFIX = 1  # text starts with the query
    WORDS = 2  # every query word is a prefix of some word of the text, in any order
    SUBSTRING = 3  # the query occurs in the text


@lru_cache(maxsize=_CACHE_SIZE)
def normalise(text: str) -> str:
    """Casefolded, trimmed, with each whitespace run collapsed to one space."""
    return ' '.join(text.casefold().split())


@lru_cache(maxsize=_CACHE_SIZE)
def words(text: str) -> tuple[str, ...]:
    """The normalised text split on any run of characters that are not letters or digits (`_` and `.` break words)."""
    return tuple(word for word in _BREAKS.split(normalise(text)) if word)


def match_class(query: str, text: str) -> MatchClass | None:
    """How `text` matches `query`, or None; an empty query matches nothing."""
    wanted = normalise(query)
    if not wanted:
        return None
    found = normalise(text)
    if found == wanted:
        return MatchClass.EXACT
    if found.startswith(wanted):
        return MatchClass.PREFIX
    query_words = words(query)
    if not all(part in found for part in query_words):
        return None  # each later class needs every query word somewhere in the text: a cheap reject for most texts
    if query_words and all(any(word.startswith(part) for word in words(text)) for part in query_words):
        return MatchClass.WORDS
    if wanted in found:
        return MatchClass.SUBSTRING
    return None


def best_class(query: str, texts: Iterable[str]) -> MatchClass | None:
    """The best class over a candidate's fields; None when no field matches."""
    classes = [found for found in (match_class(query, text) for text in texts) if found is not None]
    return min(classes, default=None)


def haystack(texts: Iterable[str]) -> str:
    """A candidate's normalised fields in one string, for `may_match`; built once for a fixed candidate."""
    return '\n'.join(normalise(text) for text in texts)


def may_match(query: str, prepared: str) -> bool:
    """False when no field of the candidate can match: every match class needs each query word in one field."""
    return all(part in prepared for part in words(query))


def sort_key(found: MatchClass, tie_break: int, primary: str) -> tuple[int, int, int, str]:
    """`(class, tie-break, len(primary text), primary text)`: the tie-break is 0 except for a concept bound in fewer
    than four waves, which gets 1."""
    return (found, tie_break, len(primary), primary)
