"""User domains: named, ordered lists of concept keys kept by the user beside the read-only built-in domains."""

from __future__ import annotations

from dataclasses import dataclass
import re

from .definitions import BUILT_IN_DOMAINS, Domain

USER_ID = re.compile(r'user-([1-9][0-9]*)', re.ASCII)
MAX_NAME = 80


@dataclass(frozen=True)
class UserDomain:
    """`based_on` is the built-in domain this one was first copied from, if any."""

    number: int
    name: str
    concepts: tuple[str, ...]
    based_on: Domain | None

    @property
    def id(self) -> str:
        return f'user-{self.number}'


def user_number(identifier: str) -> int | None:
    """The number in a user domain id (`user-3`), or None if `identifier` is not one."""
    match = USER_ID.fullmatch(identifier)
    return int(match.group(1)) if match else None


def built_in_key(identifier: str) -> Domain | None:
    return Domain(identifier) if identifier in set(Domain) else None


def same_name(first: str, second: str) -> bool:
    """Domain names are compared ignoring case."""
    return first.casefold() == second.casefold()


def reserved(name: str) -> bool:
    """Built-in domain titles cannot name a user domain."""
    return any(same_name(name, definition.title) for definition in BUILT_IN_DOMAINS)
