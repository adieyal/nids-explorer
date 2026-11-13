from __future__ import annotations

from explorer.modules.concepts import ConceptsFacade, Entity
from explorer.modules.distributions import DistributionsFacade

from ..domain.cards import ConceptCard, concept_card, not_collected_card
from ..domain.definitions import Domain, built_in


def domain_cards(
    concepts: ConceptsFacade,
    distributions: DistributionsFacade,
    domain: Domain,
    wave: int,
    pid: int,
    hhid: int | None,
    persons: frozenset[int] | None,
    cohort_name: str | None,
) -> tuple[ConceptCard, ...]:
    cards: list[ConceptCard] = []
    for key in built_in(domain).concepts:
        concept = concepts.get_concept(key)
        plan = concepts.plan(key, wave)
        if not plan.sources:
            cards.append(not_collected_card(concept, wave))
            continue
        current = pid if concept.entity is Entity.PERSON else hhid
        position = distributions.position(plan, current=current, persons=persons)
        variable = concepts.source_variable(wave, position.source)
        labels = variable.codes if variable is not None else {}
        cards.append(concept_card(concept, wave, position, labels, hhid is not None, cohort_name))
    return tuple(cards)
