from __future__ import annotations

from ..domain.weights import WeightKind
from .dtos import Diagnostic


class ConceptNotFound(LookupError):
    """No concept has the requested key."""


class ConceptDefinitionError(ValueError):
    """A concept definition file is malformed and cannot be read into concepts."""


class ConceptInvalid(Exception):
    """The concept's definition can't be read or no longer checks (an input is gone, changed kind or is itself
    invalid), so it has no values."""

    def __init__(self, key: str, issues: tuple[Diagnostic, ...]) -> None:
        super().__init__(f'{key} is invalid: {"; ".join(issue.message for issue in issues)}')
        self.key = key
        self.issues = issues


class ConceptConflict(Exception):
    """The key is already taken by another user concept."""

    def __init__(self, key: str) -> None:
        super().__init__(f'The key {key!r} is already taken.')
        self.key = key


class ConceptInUse(Exception):
    """Other user concepts read the concept, so it can't be deleted."""

    def __init__(self, key: str, dependents: tuple[str, ...]) -> None:
        super().__init__(f'{key} is read by {", ".join(dependents)}.')
        self.key = key
        self.dependents = dependents


class InvalidConceptRequest(ValueError):
    """The request is malformed: a bad key or title, a key that is not a user concept's, or a definition with errors
    (`issues`)."""

    def __init__(self, message: str, issues: tuple[Diagnostic, ...] = ()) -> None:
        super().__init__(message)
        self.message = message
        self.issues = issues


class WeightUnavailable(LookupError):
    """The kind of weight has no source in the wave (the panel weight in wave 1)."""

    def __init__(self, kind: WeightKind, wave: int) -> None:
        super().__init__(f'There is no {kind.value} weight in wave {wave}.')
        self.kind = kind
        self.wave = wave
