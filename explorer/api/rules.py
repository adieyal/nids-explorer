"""Rule routes over JSON (docs/design/phase5.md §8.1): parse the body, check the rule, serialize.

`CohortNotFound` and `CohortInvalid` for the cohort scope are mapped app-wide by `scope.scope_errors`.
"""

from __future__ import annotations

from flask import Blueprint, Response, request

from explorer.modules.cohorts import CohortsFacade, ResolvedCohort
from explorer.modules.rules import Diagnostic, RuleCheck, RulesFacade

from .scope import Json, diagnostic_json, error_response, json_response

MAX_TEXT = 4_000
TOO_LONG = f'A rule has at most {MAX_TEXT:,} characters.'
FIELDS = frozenset({'text', 'wave', 'cohort', 'count', 'sql'})


class InvalidRuleRequest(ValueError):
    """The request body is malformed."""


def rule_routes(rules: RulesFacade, cohorts: CohortsFacade) -> Blueprint:
    routes = Blueprint('rules', __name__)

    @routes.post('/rules/check')
    def rule_check() -> Response:
        body = _body()
        text = body.get('text')
        if not isinstance(text, str):
            raise InvalidRuleRequest('text must be text.')
        cohort = _cohort(body, cohorts)
        wave = _wave(body, cohort)
        counting, explaining = _flag(body, 'count', True), _flag(body, 'sql', False)
        if len(text) > MAX_TEXT:
            too_long = RuleCheck(None, None, None, (Diagnostic(TOO_LONG, None, None),), (), None, None, None, None)
            return json_response(check_json(too_long))
        try:
            found = rules.check(
                text, wave, count=counting, sql=explaining, within=cohort.members if cohort is not None else None
            )
        except ValueError as error:  # a wave that does not exist
            raise InvalidRuleRequest(str(error)) from None
        return json_response(check_json(found))

    @routes.errorhandler(InvalidRuleRequest)
    def invalid_request(error: InvalidRuleRequest) -> tuple[Response, int]:
        return error_response(400, 'invalid_request', str(error)), 400

    return routes


def check_json(found: RuleCheck) -> Json:
    return {
        'ok': not found.errors,
        'filters': None if found.filters is None else list(found.filters),
        'readable': found.readable,
        'errors': [diagnostic_json(error) for error in found.errors],
        'warnings': [diagnostic_json(warning) for warning in found.warnings],
        'count': found.count,
        'population': found.population,
        'sql': found.sql,
        'elapsed_ms': found.elapsed_ms,
    }


def _body() -> Json:
    body: object = request.get_json(silent=True)
    if not isinstance(body, dict):
        raise InvalidRuleRequest('Send the rule check as a JSON object.')
    unknown = sorted(str(key) for key in body if key not in FIELDS)
    if unknown:
        raise InvalidRuleRequest(f'Unknown rule check fields: {", ".join(unknown)}.')
    return {str(key): value for key, value in body.items()}


def _cohort(body: Json, cohorts: CohortsFacade) -> ResolvedCohort | None:
    """The cohort the rule is counted within; an empty id means none."""
    identifier = body.get('cohort')
    if identifier is not None and not isinstance(identifier, str):
        raise InvalidRuleRequest('cohort must be a cohort ID or null.')
    return cohorts.resolve(identifier) if identifier else None


def _wave(body: Json, cohort: ResolvedCohort | None) -> int:
    """The wave sent, else the cohort's. The facade checks the range."""
    wave = body.get('wave')
    if wave is None:
        if cohort is None:
            raise InvalidRuleRequest('Send wave.')
        return cohort.wave
    if isinstance(wave, bool) or not isinstance(wave, int):
        raise InvalidRuleRequest('wave must be a whole number.')
    return wave


def _flag(body: Json, name: str, default: bool) -> bool:
    value = body.get(name, default)
    if not isinstance(value, bool):
        raise InvalidRuleRequest(f'{name} must be true or false.')
    return value
