from __future__ import annotations

from collections.abc import Sequence

from explorer.modules.concepts import ConceptNotFound, ConceptsFacade, Entity, WeightKind
from explorer.modules.distributions import DistributionsFacade

from ..domain.cards import ConceptCard, concept_card, not_collected_card
from ..domain.definitions import BUILT_IN_DOMAINS, DomainDefinition, built_in
from ..domain.user import MAX_NAME, UserDomain, built_in_key, reserved, same_name, user_number
from .dtos import DomainEntry
from .errors import DomainConflict, DomainNotFound, InvalidDomain
from .ports import DomainStore


def domain_cards(
    concepts: ConceptsFacade,
    distributions: DistributionsFacade,
    keys: Sequence[str],
    wave: int,
    pid: int | None,
    hhid: int | None,
    persons: frozenset[int] | None,
    cohort_name: str | None,
    weight: WeightKind | None = None,
) -> tuple[ConceptCard, ...]:
    """One card per key for person `pid` (None: no person, for household concepts only), reading household concepts
    for household `hhid`. With `weight`, each card ranks the record among the units that carry the wave's
    cross-sectional weight. Raises `ConceptNotFound` for a key that names no concept, and `WeightsUnavailable` for a
    panel weight."""
    cards: list[ConceptCard] = []
    for key in keys:
        concept = concepts.get_concept(key)
        plan = concepts.plan(key, wave)
        if not plan.collected:
            cards.append(not_collected_card(concept, wave))
            continue
        current = pid if concept.entity is Entity.PERSON else hhid
        position = distributions.position(plan, current=current, persons=persons, weight=weight)
        variable = concepts.source_variable(wave, position.source) if position.source is not None else None
        labels = variable.codes if variable is not None else {}
        cards.append(concept_card(concept, wave, position, labels, hhid is not None, cohort_name))
    return tuple(cards)


def household_keys(concepts: ConceptsFacade, keys: Sequence[str]) -> tuple[str, ...]:
    """The keys naming household concepts that still exist."""
    found: list[str] = []
    for key in keys:
        try:
            concept = concepts.get_concept(key)
        except ConceptNotFound:
            continue
        if concept.entity is Entity.HOUSEHOLD:
            found.append(key)
    return tuple(found)


def list_domains(store: DomainStore) -> tuple[DomainEntry, ...]:
    return (*(_built_in_entry(definition) for definition in BUILT_IN_DOMAINS), *map(_user_entry, store.all()))


def get_domain(store: DomainStore, identifier: str) -> DomainEntry:
    key = built_in_key(identifier)
    if key is not None:
        return _built_in_entry(built_in(key))
    return _user_entry(_user_domain(store, identifier))


def create_domain(store: DomainStore, concepts: ConceptsFacade, name: str, keys: Sequence[str]) -> DomainEntry:
    return _user_entry(store.add(_free_name(store, name, None), _concept_keys(concepts, keys), None))


def duplicate_domain(store: DomainStore, identifier: str, name: str) -> DomainEntry:
    """A new user domain with the concepts of `identifier`, based on the built-in domain it is or was copied from."""
    original = get_domain(store, identifier)
    based_on = built_in_key(original.id) if original.builtin else original.based_on
    return _user_entry(store.add(_free_name(store, name, None), original.concepts, based_on))


def update_domain(
    store: DomainStore,
    concepts: ConceptsFacade,
    identifier: str,
    name: str | None,
    keys: Sequence[str] | None,
) -> DomainEntry:
    if name is None and keys is None:
        raise InvalidDomain('Give a new name or concept list.')
    domain = _user_domain(store, identifier)
    changed = UserDomain(
        domain.number,
        domain.name if name is None else _free_name(store, name, domain.number),
        domain.concepts if keys is None else _concept_keys(concepts, keys),
        domain.based_on,
    )
    if not store.replace(changed):
        raise DomainNotFound(f'No domain has the id {identifier!r}.')
    return _user_entry(changed)


def delete_domain(store: DomainStore, identifier: str) -> None:
    if not store.remove(_user_domain(store, identifier).number):
        raise DomainNotFound(f'No domain has the id {identifier!r}.')


def _user_domain(store: DomainStore, identifier: str) -> UserDomain:
    """The user domain `identifier` names; a built-in domain cannot be changed."""
    if built_in_key(identifier) is not None:
        raise DomainConflict(f'The built-in domain {identifier!r} cannot be changed; duplicate it instead.')
    number = user_number(identifier)
    domain = store.get(number) if number is not None else None
    if domain is None:
        raise DomainNotFound(f'No domain has the id {identifier!r}.')
    return domain


def _free_name(store: DomainStore, name: str, number: int | None) -> str:
    """`name` without surrounding spaces, checked to be usable by user domain `number` (None for a new domain)."""
    cleaned = name.strip()
    if not 1 <= len(cleaned) <= MAX_NAME:
        raise InvalidDomain(f'Use a domain name between 1 and {MAX_NAME} characters.')
    if reserved(cleaned):
        raise DomainConflict(f'{cleaned!r} is the name of a built-in domain. Choose a different name.')
    if any(same_name(cleaned, other.name) for other in store.all() if other.number != number):
        raise DomainConflict(f'A domain called {cleaned!r} already exists. Choose a different name.')
    return cleaned


def _concept_keys(concepts: ConceptsFacade, keys: Sequence[str]) -> tuple[str, ...]:
    seen: set[str] = set()
    for key in keys:
        if key in seen:
            raise InvalidDomain(f'The concept {key!r} is listed more than once.')
        seen.add(key)
        try:
            concepts.get_concept(key)
        except ConceptNotFound:
            raise InvalidDomain(f'No concept is called {key!r}.') from None
    return tuple(keys)


def _built_in_entry(definition: DomainDefinition) -> DomainEntry:
    return DomainEntry(str(definition.key), definition.title, True, None, definition.concepts)


def _user_entry(domain: UserDomain) -> DomainEntry:
    return DomainEntry(domain.id, domain.name, False, domain.based_on, domain.concepts)
