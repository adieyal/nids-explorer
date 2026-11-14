"""Concept routes over JSON (docs/design/phase5.md §8.2): reading concepts, checking a definition, and creating,
changing and deleting a user's own concepts.

The detail's catalogue fields come from `detail`, which the app passes in (the wire type is `protocol.ConceptDetail`
and the API may not import it); this module adds `provenance`'s companions: `definition`, `status` and `issues`.
"""

from __future__ import annotations

from collections.abc import Callable

from flask import Blueprint, Response, abort, jsonify, request

from explorer.modules.concepts import (
    Concept,
    ConceptConflict,
    ConceptInUse,
    ConceptInvalid,
    ConceptNotFound,
    ConceptsFacade,
    DefinitionCheck,
    Diagnostic,
    InvalidConceptRequest,
    Status,
    UserConceptSummary,
)
from explorer.modules.distributions import DistributionsFacade
from explorer.modules.language import format_definition

from .scope import Json, diagnostic_json, json_response

type Detail = Callable[[Concept, tuple[int, ...]], Json]
"""The catalogue entry of a concept and the waves it is read in, as the wire carries it."""

SEARCH_LIMIT = 100
TEXT_LIMIT = 160


def concept_routes(concepts: ConceptsFacade, distributions: DistributionsFacade, detail: Detail) -> Blueprint:
    routes = Blueprint('concepts', __name__)

    def detail_json(key: str) -> Json:
        """Raises `ConceptNotFound`. A user concept that no longer checks has no catalogue entry, so its detail has
        no kind, entity, states or sources."""
        try:
            concept = concepts.get_concept(key)
        except ConceptInvalid as error:
            return invalid_json(next(summary for summary in concepts.user_concepts() if summary.key == key), error)
        definition = None if concept.definition is None else format_definition(concept.definition)
        found = detail(concept, concepts.bound_waves(key))
        return {**found, 'definition': definition, 'status': str(Status.OK), 'issues': []}

    @routes.get('/concepts/<key>/coverage')
    def concept_coverage(key: str) -> Response:
        try:
            coverage = distributions.coverage(key)
        except ConceptNotFound:
            abort(404, description=f'No concept is called {key!r}.')
        return jsonify(key=key, waves=coverage)

    @routes.get('/concepts/search')
    def concept_search() -> Response:
        limit = _limit()
        if limit > SEARCH_LIMIT:
            abort(400, description=f'limit must be at most {SEARCH_LIMIT}.')
        return jsonify(concepts.search(_text('q'), limit))

    @routes.get('/concepts/<key>')
    def concept_detail(key: str) -> Response:
        try:
            return json_response(detail_json(key))
        except ConceptNotFound:
            abort(404, description=f'No concept is called {key!r}.')

    @routes.get('/concepts')
    def concept_list() -> Response:
        if request.args.get('provenance') != 'user':
            raise InvalidConceptRequest('Send provenance=user: only your own concepts are listed here.')
        return json_response({'concepts': [summary_json(summary) for summary in concepts.user_concepts()]})

    @routes.post('/concepts/check')
    def concept_check() -> Response:
        body = _body(frozenset({'definition', 'key'}))
        key = _text_field(body, 'key')
        return json_response(check_json(concepts.check_definition(_required(body, 'definition'), key)))

    @routes.post('/concepts')
    def concept_create() -> tuple[Response, int]:
        body = _body(frozenset({'key', 'title', 'definition', 'unit', 'note'}))
        if body.keys() != {'key', 'title', 'definition', 'unit', 'note'}:
            raise InvalidConceptRequest('Send key, title, definition, unit and note.')
        key = _required(body, 'key')
        concepts.create_concept(
            key,
            _required(body, 'title'),
            _required(body, 'definition'),
            _text_field(body, 'unit'),
            _required(body, 'note'),
        )
        return json_response(detail_json(key)), 201

    @routes.patch('/concepts/<key>')
    def concept_update(key: str) -> Response:
        body = _body(frozenset({'title', 'definition', 'unit', 'note'}))
        if not body:
            raise InvalidConceptRequest('Send at least one of title, definition, unit and note.')
        concepts.update_concept(
            key,
            title=_text_field(body, 'title'),
            definition_text=_text_field(body, 'definition'),
            unit=_text_field(body, 'unit'),
            clear_unit='unit' in body and body['unit'] is None,
            note=_text_field(body, 'note'),
        )
        return json_response(detail_json(key))

    @routes.delete('/concepts/<key>')
    def concept_delete(key: str) -> Response:
        concepts.delete_concept(key)
        return Response(status=204, headers={'Cache-Control': 'no-store'})

    @routes.errorhandler(InvalidConceptRequest)
    def invalid_request(error: InvalidConceptRequest) -> tuple[Response, int]:
        return _error(400, 'invalid_request', error.message, issues=error.issues), 400

    @routes.errorhandler(ConceptNotFound)
    def not_found(error: ConceptNotFound) -> tuple[Response, int]:
        return _error(404, 'concept_not_found', f'No concept is called {error.args[0]!r}.'), 404

    @routes.errorhandler(ConceptConflict)
    def key_taken(error: ConceptConflict) -> tuple[Response, int]:
        return _error(409, 'key_taken', str(error)), 409

    @routes.errorhandler(ConceptInUse)
    def concept_in_use(error: ConceptInUse) -> tuple[Response, int]:
        return _error(409, 'concept_in_use', str(error), dependents=list(error.dependents)), 409

    return routes


def check_json(check: DefinitionCheck) -> Json:
    """`kind`, `unit`, `entity`, `waves` and `states` are null when there are errors."""
    valid = not check.errors
    return {
        'ok': valid,
        'errors': [diagnostic_json(error) for error in check.errors],
        'warnings': [diagnostic_json(warning) for warning in check.warnings],
        'readable': check.readable,
        'kind': None if check.kind is None else str(check.kind),
        'unit': check.unit,
        'entity': None if check.entity is None else str(check.entity),
        'waves': list(check.waves) if valid else None,
        'states': None
        if check.states is None
        else [{'key': state.key, 'label': state.label} for state in check.states],
    }


def summary_json(summary: UserConceptSummary) -> Json:
    return {
        'key': summary.key,
        'title': summary.title,
        'kind': None if summary.kind is None else str(summary.kind),
        'unit': summary.unit,
        'entity': None if summary.entity is None else str(summary.entity),
        'waves': list(summary.waves),
        'status': str(summary.status),
        'issues': [diagnostic_json(issue) for issue in summary.issues],
        'updated': summary.updated,
    }


def invalid_json(summary: UserConceptSummary, error: ConceptInvalid) -> Json:
    return {
        'key': summary.key,
        'title': summary.title,
        'entity': None,
        'kind': None,
        'unit': summary.unit,
        'note': summary.note,
        'states': [],
        'waves': [],
        'bindings': [],
        'buckets': [],
        'provenance': 'user',
        'definition': summary.definition,
        'status': str(Status.INVALID),
        'issues': [diagnostic_json(issue) for issue in error.issues],
    }


def _error(status: int, code: str, message: str, issues: tuple[Diagnostic, ...] = (), **fields: object) -> Response:
    """The error envelope of phase 4 §7, with `issues` as diagnostics and any `fields` beside the message."""
    error: Json = {'status': status, 'code': code, 'message': message, **fields}
    if issues:
        error['issues'] = [diagnostic_json(issue) for issue in issues]
    return json_response({'error': error})


def _body(allowed: frozenset[str]) -> Json:
    body: object = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise InvalidConceptRequest('Send the concept as a JSON object.')
    unknown = sorted(str(key) for key in body if key not in allowed)
    if unknown:
        raise InvalidConceptRequest(f'Unknown concept fields: {", ".join(unknown)}.')
    return {str(key): value for key, value in body.items()}


def _text_field(body: Json, name: str) -> str | None:
    value = body.get(name)
    if value is not None and not isinstance(value, str):
        raise InvalidConceptRequest(f'{name} must be text.')
    return value


def _required(body: Json, name: str) -> str:
    value = _text_field(body, name)
    if value is None:
        raise InvalidConceptRequest(f'Send {name}.')
    return value


def _limit() -> int:
    try:
        value = int(request.args.get('limit', '20'))
        if not 1 <= value <= 2**53 - 1:
            raise ValueError('limit must be a positive whole number.')
        return value
    except ValueError as error:
        abort(400, description=str(error))


def _text(name: str) -> str:
    value = request.args.get(name, '').strip()
    if len(value) > TEXT_LIMIT:
        abort(400, description=f'{name} must be no longer than {TEXT_LIMIT} characters.')
    return value
