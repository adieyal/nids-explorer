"""Select people for legacy `Filters` the way the app does: translate them to `f=` filters, then match them."""

from __future__ import annotations

import atexit
from collections.abc import Iterable

from explorer.composition import build_concepts, build_rules, connect
from explorer.data import Dataset, Filters
from tests.user_concepts import temp_store_path

_SURVEY = connect()
atexit.register(_SURVEY.close)  # the connection lives as long as the test process
RULES = build_rules(_SURVEY, build_concepts(_SURVEY, temp_store_path()))


def matching(filters: Filters, extra: Iterable[str] = ()) -> tuple[int, ...] | None:
    """The people `filters` and `extra` filters select in `filters.wave`; None when there are no filters."""
    predicate = RULES.parse_filters((*filters.predicate_filters(), *extra))
    return RULES.matching_people(predicate, filters.wave) if predicate else None


def selected(filters: Filters, scope_ids: tuple[int, ...] | None = None) -> Dataset:
    """A dataset holding the people `filters` select, within the saved cohort `scope_ids` if given."""
    return Dataset(scope_ids=scope_ids, selected=matching(filters))
