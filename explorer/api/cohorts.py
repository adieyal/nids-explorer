"""Cohort routes over JSON (docs/design/phase4.md §7.1–7.2): parse the body, call the facade, serialize, map errors.

`CohortNotFound` and `CohortInvalid` are mapped app-wide by `scope.scope_errors`.
"""

from __future__ import annotations

from flask import Blueprint, Response, request

from explorer.modules.cohorts import (
    CohortConflict,
    CohortDetail,
    CohortKind,
    CohortsFacade,
    CohortSummary,
    Definition,
    FromDefinition,
    FromSetOperation,
    InvalidCohortRequest,
    Origin,
    SetOperation,
    StaleVersion,
    VersionEntry,
    VersionRef,
)
from explorer.modules.rules import And, FilterSyntaxError, Issue, RulesFacade

from .scope import Json, error_response, issue_json, json_response


def cohort_routes(cohorts: CohortsFacade, rules: RulesFacade) -> Blueprint:
    routes = Blueprint('cohorts', __name__)

    def filters_json(definition: Definition | None) -> list[str] | None:
        """Canonical `f=` texts; None for a rule that cannot be read, and [] for everyone in the wave."""
        if definition is None:
            return None
        predicate = definition.predicate
        if predicate is None:
            return []
        return list(rules.format_filters(predicate if isinstance(predicate, And) else And((predicate,))))

    def definition(body: Json, wave: int) -> Definition:
        """The body's `filters` parsed into a definition at `wave`; a syntax error is a 400 naming its fragment."""
        texts = _texts(body)
        try:
            return Definition(wave, rules.parse_filters(texts))
        except FilterSyntaxError as error:
            concept, colon, _ = error.text.partition(':')
            raise InvalidCohortRequest(str(error), (Issue(concept if colon else None, str(error)),)) from None

    def detail_json(detail: CohortDetail) -> Json:
        return {
            **summary_json(detail),
            'created': detail.created,
            'issues': [issue_json(issue) for issue in detail.issues],
            'warnings': [issue_json(issue) for issue in detail.warnings],
            'filters': filters_json(detail.definition) if detail.ref.kind is CohortKind.DYNAMIC else None,
            'origin': origin_json(detail.origin),
        }

    def origin_json(origin: Origin | None) -> Json | None:
        if origin is None:
            return None
        existing = {summary.ref.id for summary in cohorts.list()}

        def ref(version: VersionRef) -> Json:
            return {
                'id': version.id,
                'name': version.name,
                'version': version.version,
                'deleted': version.id not in existing,
            }

        match origin:
            case FromDefinition(wave, found, source):
                return {
                    'kind': 'definition',
                    'wave': wave,
                    'filters': filters_json(found),
                    'source': ref(source) if source else None,
                }
            case FromSetOperation(operation, operands):
                return {'kind': 'set', 'operation': str(operation), 'operands': [ref(operand) for operand in operands]}

    def version_json(entry: VersionEntry) -> Json:
        return {
            'version': entry.version,
            'wave': entry.wave,
            'filters': filters_json(entry.definition),
            'change': str(entry.change),
            'from_version': entry.from_version,
            'created': entry.created,
        }

    @routes.get('/cohorts')
    def cohort_list() -> Response:
        return json_response({'cohorts': [summary_json(summary) for summary in cohorts.list()]})

    @routes.post('/cohorts')
    def cohort_create() -> tuple[Response, int]:
        body = _body(frozenset({'name', 'kind', 'wave', 'filters'}))
        name, kind, wave = _required_text(body, 'name'), _kind(_required_text(body, 'kind')), _wave(body)
        if wave is None or 'filters' not in body:
            raise InvalidCohortRequest('Send a name, kind, wave and filters.')
        return json_response(detail_json(cohorts.create(name, kind, definition(body, wave)))), 201

    @routes.get('/cohorts/<cohort_id>')
    def cohort_detail(cohort_id: str) -> Response:
        return json_response(detail_json(cohorts.get(cohort_id)))

    @routes.patch('/cohorts/<cohort_id>')
    def cohort_update(cohort_id: str) -> Response:
        body = _body(frozenset({'expected_version', 'name', 'wave', 'filters'}))
        expected = _required_number(body, 'expected_version')
        name, wave = _text(body, 'name'), _wave(body)
        changed: Definition | None = None
        if wave is not None or 'filters' in body:
            current = cohorts.get(cohort_id)
            if 'filters' in body and current.ref.kind is CohortKind.SNAPSHOT:
                raise InvalidCohortRequest("A snapshot's members are fixed; only its wave can change.")
            target = current.wave if wave is None else wave
            if 'filters' in body:
                changed = definition(body, target)
            elif current.ref.kind is CohortKind.SNAPSHOT:
                changed = Definition(target, None)
            elif current.definition is None:
                raise InvalidCohortRequest("This cohort's rule cannot be read; send filters with the wave.")
            else:
                changed = Definition(target, current.definition.predicate)
        return json_response(detail_json(cohorts.update(cohort_id, expected, name=name, definition=changed)))

    @routes.delete('/cohorts/<cohort_id>')
    def cohort_delete(cohort_id: str) -> Response:
        cohorts.delete(cohort_id)
        return Response(status=204, headers={'Cache-Control': 'no-store'})

    @routes.post('/cohorts/<cohort_id>/duplicate')
    def cohort_duplicate(cohort_id: str) -> tuple[Response, int]:
        name = _required_text(_body(frozenset({'name'})), 'name')
        return json_response(detail_json(cohorts.duplicate(cohort_id, name))), 201

    @routes.post('/cohorts/<cohort_id>/snapshot')
    def cohort_snapshot(cohort_id: str) -> tuple[Response, int]:
        name = _required_text(_body(frozenset({'name'})), 'name')
        return json_response(detail_json(cohorts.snapshot(cohort_id, name))), 201

    @routes.post('/cohorts/combine')
    def cohort_combine() -> tuple[Response, int]:
        body = _body(frozenset({'operation', 'a', 'b', 'name'}))
        operation = _operation(_required_text(body, 'operation'))
        a, b, name = _required_text(body, 'a'), _required_text(body, 'b'), _required_text(body, 'name')
        return json_response(detail_json(cohorts.combine(operation, a, b, name))), 201

    @routes.get('/cohorts/<cohort_id>/versions')
    def cohort_versions(cohort_id: str) -> Response:
        return json_response({'versions': [version_json(entry) for entry in cohorts.versions(cohort_id)]})

    @routes.post('/cohorts/<cohort_id>/restore')
    def cohort_restore(cohort_id: str) -> Response:
        body = _body(frozenset({'version', 'expected_version'}))
        version, expected = _required_number(body, 'version'), _required_number(body, 'expected_version')
        return json_response(detail_json(cohorts.restore(cohort_id, version, expected)))

    @routes.errorhandler(InvalidCohortRequest)
    def invalid_request(error: InvalidCohortRequest) -> tuple[Response, int]:
        return error_response(400, 'invalid_request', error.message, error.issues), 400

    @routes.errorhandler(StaleVersion)
    def stale_version(error: StaleVersion) -> tuple[Response, int]:
        return error_response(409, 'cohort_stale', str(error)), 409

    @routes.errorhandler(CohortConflict)
    def name_taken(error: CohortConflict) -> tuple[Response, int]:
        return error_response(409, 'name_taken', error.message), 409

    return routes


def summary_json(summary: CohortSummary | CohortDetail) -> Json:
    return {
        'id': summary.ref.id,
        'name': summary.ref.name,
        'kind': str(summary.ref.kind),
        'version': summary.ref.version,
        'wave': summary.wave,
        'updated': summary.updated,
        'status': str(summary.status),
        'count': summary.count,
    }


def _body(allowed: frozenset[str]) -> Json:
    body: object = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise InvalidCohortRequest('Send the cohort as a JSON object.')
    unknown = sorted(str(key) for key in body if key not in allowed)
    if unknown:
        raise InvalidCohortRequest(f'Unknown cohort fields: {", ".join(unknown)}.')
    return {str(key): value for key, value in body.items()}


def _text(body: Json, name: str) -> str | None:
    value = body.get(name)
    if value is not None and not isinstance(value, str):
        raise InvalidCohortRequest(f'{name} must be text.')
    return value


def _required_text(body: Json, name: str) -> str:
    value = _text(body, name)
    if value is None:
        raise InvalidCohortRequest(f'Send {name}.')
    return value


def _number(body: Json, name: str) -> int | None:
    value = body.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidCohortRequest(f'{name} must be a whole number.')
    return value


def _required_number(body: Json, name: str) -> int:
    value = _number(body, name)
    if value is None:
        raise InvalidCohortRequest(f'Send {name}.')
    return value


def _wave(body: Json) -> int | None:
    """The facade checks the range."""
    return _number(body, 'wave')


def _texts(body: Json) -> tuple[str, ...]:
    value = body.get('filters')
    if not isinstance(value, list) or not all(isinstance(text, str) for text in value):
        raise InvalidCohortRequest('filters must be a list of f= texts.')
    return tuple(str(text) for text in value)


def _kind(text: str) -> CohortKind:
    try:
        return CohortKind(text)
    except ValueError:
        raise InvalidCohortRequest('kind must be dynamic or snapshot.') from None


def _operation(text: str) -> SetOperation:
    try:
        return SetOperation(text)
    except ValueError:
        raise InvalidCohortRequest('operation must be union, intersection or difference.') from None
