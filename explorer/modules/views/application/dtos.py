from __future__ import annotations

from dataclasses import dataclass

from explorer.modules.rules import Issue

from ..domain.params import Param, ViewPage


@dataclass(frozen=True)
class StoredView:
    """A view as kept by the store; `params` are in their saved order."""

    id: str
    name: str
    page: ViewPage
    params: tuple[Param, ...]
    created: str
    updated: str


@dataclass(frozen=True)
class View:
    """A saved view with the problems its parameters have now (a concept may have been removed since it was saved).
    A view with issues is still listed and applicable."""

    id: str
    name: str
    page: ViewPage
    params: tuple[Param, ...]
    issues: tuple[Issue, ...]
    updated: str
