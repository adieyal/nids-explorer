"""The cohort scope of a data request (docs/design/phase4.md §7.4, ADR 0010): `cohort=<id>` and, for comparable
endpoints, `vs=<id>`. A cohort that does not exist answers 404 and one whose rule is invalid answers 409; neither ever
falls back to the entire dataset."""

from __future__ import annotations

from dataclasses import dataclass

from flask import Blueprint, Request, Response, jsonify

from explorer.modules.cohorts import CohortInvalid, CohortNotFound, CohortRef, CohortsFacade, ResolvedCohort
from explorer.modules.concepts import Diagnostic as ConceptDiagnostic
from explorer.modules.rules import Diagnostic as RuleDiagnostic
from explorer.modules.rules import Issue

COHORT = 'cohort'
VERSUS = 'vs'

type Json = dict[str, object]


@dataclass(frozen=True)
class Scope:
    """`a` is None for the entire dataset; `b` is the comparison cohort, None without `vs`."""

    a: ResolvedCohort | None
    b: ResolvedCohort | None


def scope(request: Request, cohorts: CohortsFacade, *, compare: bool = False) -> Scope:
    """The request's cohorts. `vs` is read only by comparable endpoints (`compare`); others ignore it. An empty value
    means none. Raises `CohortNotFound` or `CohortInvalid`, which `scope_errors` maps to 404 and 409."""
    return Scope(_resolve(request, cohorts, COHORT), _resolve(request, cohorts, VERSUS) if compare else None)


def _resolve(request: Request, cohorts: CohortsFacade, name: str) -> ResolvedCohort | None:
    identifier = request.args.get(name, '')
    return cohorts.resolve(identifier) if identifier else None


def scope_errors() -> Blueprint:
    """App-wide handlers for the errors any cohort-scoped route can raise."""
    errors = Blueprint('scope_errors', __name__)

    @errors.app_errorhandler(CohortNotFound)
    def cohort_not_found(error: CohortNotFound) -> tuple[Response, int]:
        return error_response(404, 'cohort_not_found', str(error), cohort=error.cohort_id), 404

    @errors.app_errorhandler(CohortInvalid)
    def cohort_invalid(error: CohortInvalid) -> tuple[Response, int]:
        return error_response(409, 'cohort_invalid', str(error), error.issues, ref_json(error.ref)), 409

    return errors


def ref_json(ref: CohortRef) -> Json:
    return {'id': ref.id, 'name': ref.name, 'kind': str(ref.kind), 'version': ref.version}


def issue_json(issue: Issue) -> Json:
    return {'concept': issue.concept, 'message': issue.message}


def diagnostic_json(diagnostic: RuleDiagnostic | ConceptDiagnostic) -> Json:
    """A problem with a rule or definition text (docs/design/phase5.md §8); `start` and `end` are code points."""
    span = diagnostic.span
    return {
        'message': diagnostic.message,
        'concept': diagnostic.concept,
        'start': None if span is None else span.start,
        'end': None if span is None else span.end,
    }


def error_response(
    status: int, code: str, message: str, issues: tuple[Issue, ...] = (), cohort: Json | str | None = None
) -> Response:
    """The error envelope of §7: `issues` and `cohort` are added only when given."""
    error: Json = {'status': status, 'code': code, 'message': message}
    if issues:
        error['issues'] = [issue_json(issue) for issue in issues]
    if cohort is not None:
        error['cohort'] = cohort
    return json_response({'error': error})


def json_response(payload: Json) -> Response:
    response = jsonify(payload)
    response.headers['Cache-Control'] = 'no-store'
    return response
