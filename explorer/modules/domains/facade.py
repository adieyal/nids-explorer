from __future__ import annotations

from explorer.modules.concepts import ConceptsFacade
from explorer.modules.distributions import DistributionsFacade

from .application.use_cases import domain_cards
from .domain.cards import ConceptCard
from .domain.definitions import BUILT_IN_DOMAINS, Domain, DomainDefinition


class DomainsFacade:
    def __init__(self, concepts: ConceptsFacade, distributions: DistributionsFacade) -> None:
        self._concepts = concepts
        self._distributions = distributions

    @classmethod
    def from_ports(cls, *, concepts: ConceptsFacade, distributions: DistributionsFacade) -> DomainsFacade:
        return cls(concepts, distributions)

    def definitions(self) -> tuple[DomainDefinition, ...]:
        return BUILT_IN_DOMAINS

    def cards(
        self,
        domain: Domain,
        wave: int,
        *,
        pid: int,
        hhid: int | None,
        persons: frozenset[int] | None,
        cohort_name: str | None,
    ) -> tuple[ConceptCard, ...]:
        """One card per concept in `domain` for person `pid`, reading household concepts for household `hhid`, and
        comparing with `persons` (a saved cohort named `cohort_name`) or, if None, everyone."""
        return domain_cards(self._concepts, self._distributions, domain, wave, pid, hhid, persons, cohort_name)
