"""An in-memory `UserConceptStore` for tests (the sqlite adapter is docs/design/phase5.md §10 P5-5b)."""

from __future__ import annotations

from explorer.modules.concepts import ConceptConflict, NewConcept, StoredConcept


class MemoryUserConceptStore:
    def __init__(self, *concepts: StoredConcept) -> None:
        self.concepts = {concept.key: concept for concept in concepts}
        self.writes = 0
        self.clock = 0

    def all(self) -> tuple[StoredConcept, ...]:
        return tuple(self.concepts[key] for key in sorted(self.concepts))

    def get(self, key: str) -> StoredConcept | None:
        return self.concepts.get(key)

    def add(self, concept: NewConcept) -> StoredConcept:
        if concept.key in self.concepts:
            raise ConceptConflict(concept.key)
        stamp = self._stamp()
        return self._put(concept, stamp, stamp)

    def replace(self, key: str, concept: NewConcept) -> StoredConcept | None:
        existing = self.concepts.get(key)
        if existing is None:
            return None
        return self._put(concept, existing.created, self._stamp())

    def remove(self, key: str) -> bool:
        if self.concepts.pop(key, None) is None:
            return False
        self.writes += 1
        return True

    def revision(self) -> int:
        return self.writes

    def _put(self, concept: NewConcept, created: str, updated: str) -> StoredConcept:
        stored = StoredConcept(
            concept.key, concept.title, concept.unit, concept.note, concept.definition, created, updated
        )
        self.concepts[concept.key] = stored
        self.writes += 1
        return stored

    def _stamp(self) -> str:
        self.clock += 1
        return f'2026-11-14T00:00:{self.clock:02d}'
