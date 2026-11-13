from __future__ import annotations

from collections.abc import Sequence

from explorer.modules.concepts import ConceptsFacade
from explorer.modules.distributions import DistributionsFacade

from .application.dtos import DomainEntry
from .application.ports import DomainStore
from .application.use_cases import (
    create_domain,
    delete_domain,
    domain_cards,
    duplicate_domain,
    get_domain,
    household_keys,
    list_domains,
    update_domain,
)
from .domain.cards import ConceptCard
from .domain.definitions import BUILT_IN_DOMAINS, DomainDefinition


class DomainsFacade:
    def __init__(self, concepts: ConceptsFacade, distributions: DistributionsFacade, store: DomainStore) -> None:
        self._concepts = concepts
        self._distributions = distributions
        self._store = store

    @classmethod
    def from_ports(
        cls, *, concepts: ConceptsFacade, distributions: DistributionsFacade, store: DomainStore
    ) -> DomainsFacade:
        return cls(concepts, distributions, store)

    def definitions(self) -> tuple[DomainDefinition, ...]:
        """The built-in domains."""
        return BUILT_IN_DOMAINS

    def list_domains(self) -> tuple[DomainEntry, ...]:
        """The built-in domains, then the user's, oldest first."""
        return list_domains(self._store)

    def get_domain(self, identifier: str) -> DomainEntry:
        """Raises `DomainNotFound` if no domain has the id."""
        return get_domain(self._store, identifier)

    def create_domain(self, name: str, concepts: Sequence[str]) -> DomainEntry:
        """Raises `InvalidDomain` for a bad name or unknown or repeated concepts, `DomainConflict` if the name is taken
        or reserved."""
        return create_domain(self._store, self._concepts, name, concepts)

    def duplicate_domain(self, identifier: str, name: str) -> DomainEntry:
        """A user domain named `name` holding the concepts of the domain `identifier`; errors as `create_domain`, or
        `DomainNotFound`."""
        return duplicate_domain(self._store, identifier, name)

    def update_domain(self, identifier: str, *, name: str | None, concepts: Sequence[str] | None) -> DomainEntry:
        """Renames the user domain and/or replaces its concepts; `DomainConflict` for a built-in domain."""
        return update_domain(self._store, self._concepts, identifier, name, concepts)

    def delete_domain(self, identifier: str) -> None:
        """`DomainConflict` for a built-in domain, `DomainNotFound` if no domain has the id."""
        delete_domain(self._store, identifier)

    def cards(
        self,
        identifier: str,
        wave: int,
        *,
        pid: int,
        hhid: int | None,
        persons: frozenset[int] | None,
        cohort_name: str | None,
    ) -> tuple[ConceptCard, ...]:
        """One card per concept in the domain `identifier` for person `pid`, reading household concepts for household
        `hhid`, and comparing with `persons` (a saved cohort named `cohort_name`) or, if None, everyone."""
        keys = get_domain(self._store, identifier).concepts
        return domain_cards(self._concepts, self._distributions, keys, wave, pid, hhid, persons, cohort_name)

    def card(
        self,
        key: str,
        wave: int,
        *,
        pid: int,
        hhid: int | None,
        persons: frozenset[int] | None,
        cohort_name: str | None,
    ) -> ConceptCard:
        """The card of concept `key` as `cards` builds it; a removed concept gets a removed card."""
        return domain_cards(self._concepts, self._distributions, (key,), wave, pid, hhid, persons, cohort_name)[0]

    def household_cards(
        self,
        identifier: str,
        wave: int,
        *,
        hhid: int,
        persons: frozenset[int] | None,
        cohort_name: str | None,
    ) -> tuple[ConceptCard, ...]:
        """Cards for the domain's household concepts only, compared with the households of `persons` (or all)."""
        keys = household_keys(self._concepts, get_domain(self._store, identifier).concepts)
        return domain_cards(self._concepts, self._distributions, keys, wave, None, hhid, persons, cohort_name)
