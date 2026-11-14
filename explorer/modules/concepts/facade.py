from __future__ import annotations

from .application.dtos import ConceptSummary, DefinitionCheck, UserConceptSummary, ValidationReport
from .application.ports import ConceptRepository, ConceptValues, RawVariables, UserConceptStore, VariableCatalogue
from .application.use_cases import (
    bound_waves,
    check_definition,
    create_concept,
    delete_concept,
    get_concept,
    get_plan,
    get_source_variable,
    get_values,
    get_weight_plan,
    list_concepts,
    search_concepts,
    update_concept,
    user_concepts,
    validate_concepts,
)
from .domain.model import Concept, MissingReason, Source, SourceVariable
from .domain.plan import ConceptValue, ValuePlan
from .domain.weights import WeightKind, WeightPlan


class ConceptsFacade:
    def __init__(
        self,
        concepts: ConceptRepository,
        catalogue: VariableCatalogue,
        values: ConceptValues,
        raw: RawVariables,
        user_concepts: UserConceptStore,
    ) -> None:
        self._concepts = concepts
        self._catalogue = catalogue
        self._values = values
        self._raw = raw
        self._user = user_concepts

    @classmethod
    def from_ports(
        cls,
        *,
        concepts: ConceptRepository,
        catalogue: VariableCatalogue,
        values: ConceptValues,
        raw: RawVariables,
        user_concepts: UserConceptStore,
    ) -> ConceptsFacade:
        return cls(concepts, catalogue, values, raw, user_concepts)

    def list_concepts(self) -> tuple[Concept, ...]:
        """The curated concepts; automatic ones are only generated on request, and user concepts are listed by
        `user_concepts`."""
        return list_concepts(self._concepts, self._user, self._raw)

    def get_concept(self, key: str) -> Concept:
        """The curated concept called `key`, else the user concept (`my.` keys), else the automatic concept for the
        `<module>.<column>` it names. Raises `ConceptNotFound` if there is none, and `ConceptInvalid` for a user
        concept whose definition no longer checks."""
        return get_concept(self._concepts, self._user, self._raw, key)

    def search(self, text: str, limit: int) -> tuple[ConceptSummary, ...]:
        """Up to `limit` concepts matching `text` by key, title or dictionary label: curated ones first, then valid user
        concepts, then automatic ones."""
        return search_concepts(self._concepts, self._user, self._raw, text, limit)

    def bound_waves(self, key: str) -> tuple[int, ...]:
        """The waves in which the concept is collected, ascending: read from a source, or for a derived concept the
        waves inferred from its inputs. Every other wave does not collect it. Raises as `get_concept` does."""
        return bound_waves(self._concepts, self._user, self._raw, key)

    def missing_reasons(self) -> frozenset[MissingReason]:
        """Every reason a concept value can be missing."""
        return frozenset(MissingReason)

    def revision(self) -> int:
        """Changes whenever a concept's meaning may change: on every write to the user concepts."""
        return self._user.revision()

    def plan(self, key: str, wave: int) -> ValuePlan:
        """How the concept is read in `wave`; a plan that is not `collected` means the wave does not collect it.
        Raises as `get_concept` does."""
        return get_plan(self._concepts, self._user, self._raw, key, wave)

    def weight_plan(self, kind: WeightKind, wave: int) -> WeightPlan:
        """How the survey weight of `kind` is read in `wave`: the plan of its weight concept. Which wave a view uses is
        its module's decision (docs/design/phase7.md §2.2). Raises `WeightUnavailable` when the concept has no source
        in `wave` (the panel weight in wave 1)."""
        return get_weight_plan(self._concepts, self._user, self._raw, kind, wave)

    def values(self, key: str, wave: int, persons: frozenset[int] | None = None) -> tuple[ConceptValue, ...]:
        """The concept relation in `wave`, for everyone or for `persons` (see `ConceptValues.values`)."""
        return get_values(self._concepts, self._user, self._raw, self._values, key, wave, persons)

    def source_variable(self, wave: int, source: Source) -> SourceVariable | None:
        """The dictionary entry, with code labels, for a source in `wave`."""
        return get_source_variable(self._catalogue, wave, source)

    def validate(self) -> ValidationReport:
        return validate_concepts(self._concepts, self._catalogue, self._user, self._raw)

    def check_definition(self, text: str, key: str | None = None) -> DefinitionCheck:
        """What `text` yields as a derived concept definition; `key` is the user concept being edited, if any."""
        return check_definition(self._concepts, self._user, self._raw, text, key)

    def user_concepts(self) -> tuple[UserConceptSummary, ...]:
        """Every user concept with its status; never raises for one concept."""
        return user_concepts(self._concepts, self._user, self._raw)

    def create_concept(self, key: str, title: str, definition_text: str, unit: str | None, note: str) -> Concept:
        """Raises `InvalidConceptRequest` (with `issues` for a definition with errors) and `ConceptConflict`."""
        return create_concept(self._concepts, self._user, self._raw, key, title, definition_text, unit, note)

    def update_concept(
        self,
        key: str,
        *,
        title: str | None = None,
        definition_text: str | None = None,
        unit: str | None = None,
        clear_unit: bool = False,
        note: str | None = None,
    ) -> Concept:
        """Changes the fields given; `clear_unit` goes back to the inferred unit. Raises `ConceptNotFound`, and
        `InvalidConceptRequest` for a curated or automatic key or when the resulting concept doesn't check."""
        return update_concept(
            self._concepts,
            self._user,
            self._raw,
            key,
            title=title,
            definition_text=definition_text,
            unit=unit,
            clear_unit=clear_unit,
            note=note,
        )

    def delete_concept(self, key: str) -> None:
        """Raises `ConceptNotFound`, `InvalidConceptRequest` for a curated or automatic key, and `ConceptInUse` while
        other user concepts read it."""
        delete_concept(self._concepts, self._user, self._raw, key)
