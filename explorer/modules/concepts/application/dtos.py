from __future__ import annotations

from dataclasses import dataclass

from ..domain.validation import Issue


@dataclass(frozen=True)
class ValidationReport:
    errors: tuple[Issue, ...]
    warnings: tuple[Issue, ...]
