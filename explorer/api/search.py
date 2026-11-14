"""Search route (docs/design/phase7.md §1.3): sectioned results over IDs, cohorts, views, concepts and variables."""

from __future__ import annotations

from dataclasses import asdict

from flask import Blueprint, Response, abort, jsonify, request

from explorer.modules.search import SearchFacade, SearchKind, SearchResults

MAX_QUERY = 100
DEFAULT_LIMIT = 5
MAX_LIMIT = 50


def search_routes(search: SearchFacade) -> Blueprint:
    blueprint = Blueprint('search', __name__)

    @blueprint.get('/search')
    def search_all() -> Response:
        query = request.args.get('q', '').strip()
        if len(query) > MAX_QUERY:
            abort(400, description=f'q must be at most {MAX_QUERY} characters.')
        response = jsonify(results_json(search.search(query, kinds_parameter(), limit_parameter())))
        response.headers['Cache-Control'] = 'no-store'
        return response

    return blueprint


def results_json(results: SearchResults) -> dict[str, object]:
    return {
        'q': results.query,
        'groups': [
            {'kind': str(group.kind), 'more': group.more, 'items': [asdict(item) for item in group.items]}
            for group in results.groups
        ],
    }


def kinds_parameter() -> frozenset[SearchKind] | None:
    text = request.args.get('kinds')
    if text is None:
        return None
    names = [name.strip() for name in text.split(',')]
    known = {str(kind) for kind in SearchKind}
    unknown = [name for name in names if name not in known]
    if unknown:
        abort(400, description=f'Unknown search kind {unknown[0]!r}; choose from {", ".join(sorted(known))}.')
    return frozenset(SearchKind(name) for name in names)


def limit_parameter() -> int:
    text = request.args.get('limit', str(DEFAULT_LIMIT))
    if not text.isascii() or not text.isdecimal() or not 1 <= int(text) <= MAX_LIMIT:
        abort(400, description=f'limit must be a whole number from 1 to {MAX_LIMIT}.')
    return int(text)
