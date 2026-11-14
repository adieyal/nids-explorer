from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass

from ..domain.ranking import MatchClass, best_class, haystack, may_match, normalise, sort_key
from ..domain.results import (
    CohortItem,
    ConceptItem,
    Group,
    HouseholdItem,
    PersonItem,
    SearchItem,
    SearchKind,
    SearchResults,
    VariableItem,
    ViewItem,
    group_order,
)
from .ports import CohortList, ConceptList, IdIndex, VariableIndex, ViewList

GENDER = 'gender'
ALL_WAVES = 4
MIN_ID_DIGITS = 2
MIN_TEXT = 2  # characters; cohorts and views also match one

type Prepared[T] = tuple[tuple[T, tuple[str, ...], str], ...]  # each candidate with its fields and their `haystack`


@dataclass(frozen=True)
class Catalogue:
    """The curated concepts with their bound waves, and the gender concept's codes (later bindings win, as the person's
    latest recorded code is the one mapped); both are fixed while the app runs."""

    concepts: Prepared[ConceptItem]
    gender_codes: Mapping[int, str]


@dataclass(frozen=True)
class Sources:
    ids: IdIndex
    catalogue: Callable[[], Catalogue]
    variables: Callable[[], Prepared[VariableItem]]
    cohorts: CohortList
    views: ViewList


def load_catalogue(concepts: ConceptList) -> Catalogue:
    curated = concepts.list_concepts()
    genders = [concept for concept in curated if concept.key == GENDER]
    if not genders:
        raise LookupError(f'The curated concepts have no {GENDER!r} concept, which person results are labelled with.')
    codes = {
        code: state
        for binding in genders[0].bindings
        for source in binding.sources
        for code, state in source.codes.items()
    }
    concept_items = (
        ConceptItem(
            concept.key, concept.title, str(concept.kind), str(concept.entity), concepts.bound_waves(concept.key)
        )
        for concept in curated
    )
    return Catalogue(_prepared(concept_items, _concept_fields), codes)


def load_variables(index: VariableIndex) -> Prepared[VariableItem]:
    """The variable columns, fixed while the app runs."""
    items = (VariableItem(entry.module, entry.column, entry.label, entry.waves) for entry in index.columns())
    return _prepared(items, _variable_fields)


def search(sources: Sources, query: str, kinds: frozenset[SearchKind] | None, limit: int) -> SearchResults:
    """Each group asks its source for `limit + 1` entries, so it knows whether there are more."""
    query = query.strip()
    groups = (_group(sources, kind, query, limit) for kind in group_order(query) if kinds is None or kind in kinds)
    return SearchResults(query, tuple(group for group in groups if group.items))


def _group(sources: Sources, kind: SearchKind, query: str, limit: int) -> Group:
    """Digits reach the ID kinds only, as `group_order` gives them only for a digits query."""
    text = normalise(query)
    match kind:
        case SearchKind.PERSON:
            return _taken(kind, _people(sources, query, limit) if len(query) >= MIN_ID_DIGITS else [], limit)
        case SearchKind.HOUSEHOLD:
            households = (
                [
                    HouseholdItem(entry.wave, entry.hhid, entry.residents)
                    for entry in sources.ids.households(query, limit + 1)
                ]
                if len(query) >= MIN_ID_DIGITS
                else []
            )
            return _taken(kind, households, limit)
        case SearchKind.COHORT:
            cohorts = [
                CohortItem(cohort.ref.id, cohort.ref.name, str(cohort.ref.kind), cohort.wave)
                for cohort in sources.cohorts.list()
            ]
            if text:
                cohorts = _ranked(text, _prepared(cohorts, _name), _named)
            return _taken(kind, cohorts, limit)
        case SearchKind.VIEW:
            views = [
                ViewItem(view.id, view.name, str(view.page), tuple(view.params)) for view in sources.views.list(None)
            ]
            if text:
                views = _ranked(text, _prepared(views, _name), _named)
            return _taken(kind, views, limit)
        case SearchKind.CONCEPT:
            concepts = _ranked(text, sources.catalogue().concepts, _concept_order) if len(text) >= MIN_TEXT else []
            return _taken(kind, concepts, limit)
        case SearchKind.VARIABLE:
            variables = _ranked(text, sources.variables(), _variable_order) if len(text) >= MIN_TEXT else []
            return _taken(kind, variables, limit)


def _taken(kind: SearchKind, found: Sequence[SearchItem], limit: int) -> Group:
    return Group(kind, len(found) > limit, tuple(found[:limit]))


def _people(sources: Sources, query: str, limit: int) -> list[PersonItem]:
    codes = sources.catalogue().gender_codes
    return [
        PersonItem(entry.pid, None if entry.gender is None else codes.get(entry.gender), entry.born, entry.waves)
        for entry in sources.ids.people(query, limit + 1)
    ]


def _name(item: CohortItem | ViewItem) -> tuple[str, ...]:
    return (item.name,)


def _concept_fields(item: ConceptItem) -> tuple[str, ...]:
    return (item.key, item.title)


def _variable_fields(item: VariableItem) -> tuple[str, ...]:
    return (item.column, item.label)


def _named(item: CohortItem | ViewItem, found: MatchClass) -> tuple[int, int, int, str]:
    return sort_key(found, 0, item.name)


def _concept_order(item: ConceptItem, found: MatchClass) -> tuple[int, int, int, str]:
    """Concepts bound in all four waves come first within a class."""
    return sort_key(found, int(len(item.waves) < ALL_WAVES), item.title)


def _variable_order(item: VariableItem, found: MatchClass) -> tuple[int, int, int, str]:
    return sort_key(found, 0, item.column)


def _prepared[T](items: Iterable[T], fields: Callable[[T], tuple[str, ...]]) -> Prepared[T]:
    return tuple((item, texts, haystack(texts)) for item in items for texts in (fields(item),))


def _ranked[T: SearchItem](
    text: str, candidates: Prepared[T], order: Callable[[T, MatchClass], tuple[int, int, int, str]]
) -> list[T]:
    """The candidates that match `text`, best first; `may_match` rejects most of them before any field is classed."""
    matches = [
        (item, found)
        for item, texts, prepared in candidates
        if may_match(text, prepared) and (found := best_class(text, texts)) is not None
    ]
    return [item for item, _ in sorted(matches, key=lambda pair: order(*pair))]
