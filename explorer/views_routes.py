"""Saved views over JSON (docs/design/phase4.md §7.5).

This Blueprint belongs at `explorer/api/views.py`; it lives here until phase 3's PR C replaces the legacy
`explorer/api.py` module with the `explorer/api/` package. Routes parse, call the facade, serialize and map errors.
"""

from __future__ import annotations

from flask import Blueprint, Response, jsonify, request

from explorer.modules.rules import Issue
from explorer.modules.views import InvalidView, Param, View, ViewConflict, ViewNotFound, ViewPage, ViewsFacade

type Json = dict[str, object]


def view_routes(views: ViewsFacade) -> Blueprint:
    routes = Blueprint('views', __name__)

    @routes.get('/views')
    def view_list() -> Response:
        page = request.args.get('page')
        return _json({'views': [_view_json(view) for view in views.list(_page(page) if page is not None else None)]})

    @routes.post('/views')
    def view_create() -> tuple[Response, int]:
        body = _body(frozenset({'name', 'page', 'params'}))
        name, page, params = _text(body, 'name'), _text(body, 'page'), _params(body)
        if name is None or page is None or params is None:
            raise InvalidView('Send a name, page and params.')
        return _json(_view_json(views.create(name, _page(page), params))), 201

    @routes.patch('/views/<view_id>')
    def view_update(view_id: str) -> Response:
        body = _body(frozenset({'name', 'params'}))
        return _json(_view_json(views.update(view_id, name=_text(body, 'name'), params=_params(body))))

    @routes.delete('/views/<view_id>')
    def view_delete(view_id: str) -> Response:
        views.delete(view_id)
        return Response(status=204, headers={'Cache-Control': 'no-store'})

    @routes.errorhandler(InvalidView)
    def invalid_view(error: InvalidView) -> tuple[Response, int]:
        return _error(400, 'invalid_request', error.message, error.issues), 400

    @routes.errorhandler(ViewNotFound)
    def view_not_found(error: ViewNotFound) -> tuple[Response, int]:
        return _error(404, 'view_not_found', str(error)), 404

    @routes.errorhandler(ViewConflict)
    def view_conflict(error: ViewConflict) -> tuple[Response, int]:
        return _error(409, 'name_taken', error.message), 409

    return routes


def _body(allowed: frozenset[str]) -> Json:
    body: object = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise InvalidView('Send the view as a JSON object.')
    unknown = sorted(str(key) for key in body if key not in allowed)
    if unknown:
        raise InvalidView(f'Unknown view fields: {", ".join(unknown)}.')
    return {str(key): value for key, value in body.items()}


def _text(body: Json, name: str) -> str | None:
    value = body.get(name)
    if value is not None and not isinstance(value, str):
        raise InvalidView(f'{name} must be text.')
    return value


def _params(body: Json) -> tuple[Param, ...] | None:
    value = body.get('params')
    if value is None:
        return None
    if not isinstance(value, list):
        raise InvalidView('params must be a list of [key, value] pairs of text.')
    pairs: list[Param] = []
    for pair in value:
        if not isinstance(pair, list) or len(pair) != 2 or not all(isinstance(part, str) for part in pair):
            raise InvalidView('params must be a list of [key, value] pairs of text.')
        pairs.append((str(pair[0]), str(pair[1])))
    return tuple(pairs)


def _page(text: str) -> ViewPage:
    try:
        return ViewPage(text)
    except ValueError:
        raise InvalidView(f'{text!r} is not a page with views.') from None


def _view_json(view: View) -> Json:
    return {
        'id': view.id,
        'name': view.name,
        'page': str(view.page),
        'params': [[key, value] for key, value in view.params],
        'issues': [_issue_json(issue) for issue in view.issues],
        'updated': view.updated,
    }


def _issue_json(issue: Issue) -> Json:
    return {'concept': issue.concept, 'message': issue.message}


def _error(status: int, code: str, message: str, issues: tuple[Issue, ...] = ()) -> Response:
    error: Json = {'status': status, 'code': code, 'message': message}
    if issues:
        error['issues'] = [_issue_json(issue) for issue in issues]
    return _json({'error': error})


def _json(payload: Json) -> Response:
    response = jsonify(payload)
    response.headers['Cache-Control'] = 'no-store'
    return response
