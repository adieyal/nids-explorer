from __future__ import annotations

from explorer.modules.concepts import ConceptNotFound
from explorer.modules.rules import Issue

from ..domain.params import InvalidName, Param, ViewPage, chart_specs, param_problems, same_name, view_name
from .dtos import StoredView, View
from .errors import InvalidView, ViewConflict, ViewNotFound
from .ports import ConceptLookup, ViewStore


def list_views(store: ViewStore, concepts: ConceptLookup, page: ViewPage | None) -> tuple[View, ...]:
    return tuple(_view(concepts, stored) for stored in store.all(page))


def get_view(store: ViewStore, concepts: ConceptLookup, view_id: str) -> View:
    return _view(concepts, _stored(store, view_id))


def create_view(
    store: ViewStore, concepts: ConceptLookup, name: str, page: ViewPage, params: tuple[Param, ...]
) -> View:
    checked = _free_name(store, name, None)
    _check(concepts, page, params)
    return _view(concepts, store.add(checked, page, params))


def update_view(
    store: ViewStore,
    concepts: ConceptLookup,
    view_id: str,
    name: str | None,
    params: tuple[Param, ...] | None,
) -> View:
    if name is None and params is None:
        raise InvalidView('Give a new name or parameters.')
    stored = _stored(store, view_id)
    checked = _free_name(store, name, view_id) if name is not None else stored.name
    if params is not None:
        _check(concepts, stored.page, params)
    replaced = store.replace(view_id, checked, stored.params if params is None else params)
    if replaced is None:
        raise ViewNotFound(view_id)
    return _view(concepts, replaced)


def delete_view(store: ViewStore, view_id: str) -> None:
    if not store.remove(view_id):
        raise ViewNotFound(view_id)


def issues(concepts: ConceptLookup, page: ViewPage, params: tuple[Param, ...]) -> tuple[Issue, ...]:
    """What is wrong with `params` as `page`'s view parameters: their shape, then concepts that do not exist."""
    found = [Issue(None, problem) for problem in param_problems(page, params)]
    keys = dict.fromkeys(key for spec in chart_specs(params) for key in (spec.concept, spec.by) if key is not None)
    for key in keys:
        try:
            concepts.get_concept(key)
        except ConceptNotFound:
            found.append(Issue(key, f'No concept is called {key!r}.'))
    return tuple(found)


def _check(concepts: ConceptLookup, page: ViewPage, params: tuple[Param, ...]) -> None:
    """Saving refuses parameters with any issue."""
    found = issues(concepts, page, params)
    if found:
        raise InvalidView('The view parameters have problems.', found)


def _view(concepts: ConceptLookup, stored: StoredView) -> View:
    return View(
        stored.id, stored.name, stored.page, stored.params, issues(concepts, stored.page, stored.params), stored.updated
    )


def _free_name(store: ViewStore, name: str, view_id: str | None) -> str:
    """`name` trimmed and checked to be free for view `view_id` (None for a new view)."""
    try:
        checked = view_name(name)
    except InvalidName as error:
        raise InvalidView(str(error)) from None
    if any(same_name(checked, other.name) for other in store.all(None) if other.id != view_id):
        raise ViewConflict(f'A view called {checked!r} already exists. Choose a different name.')
    return checked


def _stored(store: ViewStore, view_id: str) -> StoredView:
    stored = store.get(view_id)
    if stored is None:
        raise ViewNotFound(view_id)
    return stored
