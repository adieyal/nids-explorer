"""Data-quality routes (docs/design/phase7.md §4.4): flag counts and flagged people over the request's scope."""

from __future__ import annotations

from collections.abc import Callable

from flask import Blueprint, Response, abort, jsonify, request

from explorer.modules.quality import Flag, QualityFacade, UnknownFlag

PAGE_SIZE = 40

type ScopeResolver = Callable[[], frozenset[int]]


def quality_routes(quality: QualityFacade, resolve_scope: ScopeResolver) -> Blueprint:
    """`resolve_scope` reads the request's population as `/members` does: the cohort's members, or everyone, with a
    record in the wave and matching the filters there."""
    blueprint = Blueprint('quality', __name__)

    @blueprint.get('/quality')
    def counts() -> Response:
        persons = resolve_scope()
        flags = [
            {'key': count.key, 'flagged': count.flagged, 'checked': count.checked} for count in quality.counts(persons)
        ]
        return jsonify({'size': len(persons), 'flags': flags})

    @blueprint.get('/quality/<key>/people')
    def people(key: str) -> Response:
        if key not in {item.key for item in quality.flags()}:
            raise UnknownFlag(key)
        persons = resolve_scope()
        page = page_parameter()
        found = quality.people(key, persons, PAGE_SIZE, (page - 1) * PAGE_SIZE)
        pages = max(1, -(-found.total // PAGE_SIZE))
        if page > pages:
            page = pages
            found = quality.people(key, persons, PAGE_SIZE, (page - 1) * PAGE_SIZE)
        rows = [[pid, [list(pair) for pair in pairs]] for pid, pairs in found.rows]
        return jsonify({'key': key, 'total': found.total, 'page': page, 'pages': pages, 'people': rows})

    @blueprint.errorhandler(UnknownFlag)
    def unknown_flag(error: UnknownFlag) -> tuple[Response, int]:
        return jsonify({'error': {'status': 404, 'message': f'No data check is called {error.args[0]!r}.'}}), 404

    return blueprint


def flag_json(flag: Flag) -> dict[str, str]:
    """A flag's immutable definition, as the catalogue sends it."""
    return {
        'key': flag.key,
        'title': flag.title,
        'description': flag.description,
        'rule': flag.rule,
        'concept': flag.concept,
    }


def page_parameter() -> int:
    text = request.args.get('page', '1')
    if not text.isascii() or not text.isdecimal() or not 1 <= int(text) <= 2**53 - 1:
        abort(400, description='page must be a positive whole number.')
    return int(text)
