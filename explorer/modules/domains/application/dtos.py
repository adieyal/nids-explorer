from __future__ import annotations

from dataclasses import dataclass

from ..domain.definitions import Domain


@dataclass(frozen=True)
class DomainEntry:
    """A built-in or user domain as listed: built-in ids are their keys (`finances`), user ids `user-<n>`."""

    id: str
    name: str
    builtin: bool
    based_on: Domain | None
    concepts: tuple[str, ...]
