"""What kind of cohort, and how a version came about."""

from __future__ import annotations

from enum import StrEnum

WAVES = range(1, 5)


class CohortKind(StrEnum):
    DYNAMIC = 'dynamic'  # (wave, predicate), re-evaluated against the survey
    SNAPSHOT = 'snapshot'  # frozen person IDs plus their origin


class Change(StrEnum):
    CREATED = 'created'
    EDITED = 'edited'
    RESTORED = 'restored'
    IMPORTED = 'imported'
