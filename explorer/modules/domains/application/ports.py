from __future__ import annotations

from typing import Protocol

from ..domain.definitions import Domain
from ..domain.user import UserDomain


class DomainStore(Protocol):
    """Where user domains are kept. A write that would give two domains the same name, ignoring case, raises
    `DomainConflict`."""

    def all(self) -> tuple[UserDomain, ...]:
        """Every user domain, oldest first."""
        ...

    def get(self, number: int) -> UserDomain | None: ...

    def add(self, name: str, concepts: tuple[str, ...], based_on: Domain | None) -> UserDomain:
        """Stores a new domain under a number never used before."""
        ...

    def replace(self, domain: UserDomain) -> bool:
        """Overwrites the stored domain with `domain.number`; False if there is none."""
        ...

    def remove(self, number: int) -> bool:
        """False if there is no domain with `number`."""
        ...
