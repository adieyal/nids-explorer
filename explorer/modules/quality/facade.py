from __future__ import annotations

from threading import Lock

from .application.dtos import FlagCount, FlagPage, PersonFlag
from .application.ports import ConceptReadings
from .application.use_cases import counts, load_index, people, person_flags
from .domain.flags import FLAGS, Flag
from .domain.index import FlagIndex


class QualityFacade:
    """Flags are evaluated for everyone once, on first use: the survey and the curated concepts are fixed while the app
    runs, so the index is a per-process cache."""

    def __init__(self, readings: ConceptReadings) -> None:
        self._readings = readings
        self._index: FlagIndex | None = None
        self._lock = Lock()

    @classmethod
    def from_ports(cls, *, readings: ConceptReadings) -> QualityFacade:
        return cls(readings)

    def flags(self) -> tuple[Flag, ...]:
        return FLAGS

    def counts(self, persons: frozenset[int] | None) -> tuple[FlagCount, ...]:
        """Each flag's flagged and checked people, within `persons` (None: everyone). Counts are never weighted."""
        return counts(self._built(), FLAGS, persons)

    def people(self, key: str, persons: frozenset[int] | None, limit: int, offset: int) -> FlagPage:
        """The flagged people within `persons` (None: everyone), ascending pid; raises `UnknownFlag`."""
        return people(self._built(), key, persons, limit, offset)

    def person(self, pid: int) -> tuple[PersonFlag, ...]:
        """The flags raised for one person, in catalogue order."""
        return person_flags(self._built(), FLAGS, pid)

    def _built(self) -> FlagIndex:
        with self._lock:
            if self._index is None:
                self._index = load_index(self._readings, FLAGS)
            return self._index
