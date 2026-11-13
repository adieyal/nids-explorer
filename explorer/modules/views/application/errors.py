from __future__ import annotations

from explorer.modules.rules import Issue


class ViewNotFound(LookupError):
    """No view has the id."""

    def __init__(self, view_id: str) -> None:
        super().__init__(f'No view has the id {view_id!r}.')
        self.view_id = view_id


class ViewConflict(Exception):
    """The name is already taken by another view, ignoring case."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class InvalidView(ValueError):
    """The request is malformed: a bad name, page or parameter (`issues` name what is wrong)."""

    def __init__(self, message: str, issues: tuple[Issue, ...] = ()) -> None:
        super().__init__(message)
        self.message = message
        self.issues = issues
