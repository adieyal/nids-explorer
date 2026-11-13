"""Trajectory routes (docs/design/phase3.md §4.2–4.4): parse the query, call the facade, serialise, map errors."""

from __future__ import annotations

from collections.abc import Callable, Iterator
import csv
import io
from typing import Protocol

from flask import Blueprint, Response, abort, jsonify, request

from explorer.modules.concepts import ConceptNotFound
from explorer.modules.rules import Issue
from explorer.modules.trajectories import (
    Binning,
    Cohort,
    InvalidTrajectory,
    StateKind,
    TrajectoriesFacade,
    Trajectory,
    TrajectoryState,
    TransitionMatrix,
)

PAGE_SIZE = 40
DEFAULT_CONCEPT = 'employment_status'
VIEWS = ('dots', 'matrix', 'sankey')
# Labels of the three special states, which are not in any trajectory's own labels. The catalogue sends them too.
TRAJECTORY_STATE_LABELS = {
    '*missing': 'Not recorded',
    '*deceased': 'Recorded deceased',
    '*no_evidence': 'No wave evidence',
}


class AppliedFilters(Protocol):
    """The filters a request applied, as canonical `f=` texts, and their validation warnings."""

    @property
    def filters(self) -> tuple[str, ...]: ...

    @property
    def warnings(self) -> tuple[Issue, ...]: ...


type CohortResolver = Callable[[], tuple[Cohort, AppliedFilters]]


def trajectories_blueprint(trajectories: TrajectoriesFacade, resolve_cohort: CohortResolver) -> Blueprint:
    """`resolve_cohort` reads the request's cohort (the active saved cohort, else the baseline wave and filters)."""
    blueprint = Blueprint('trajectories', __name__)

    def built() -> tuple[Cohort, AppliedFilters, Trajectory]:
        key, binning = concept_parameter()
        cohort, applied = resolve_cohort()
        return cohort, applied, trajectories.trajectory(key, cohort, binning)

    @blueprint.get('/trajectories')
    def trajectory() -> Response:
        _, applied, followed = built()
        view = request.args.get('view', 'dots')
        if view not in VIEWS:
            abort(400, description=f'Choose a view: {", ".join(VIEWS)}.')
        payload = header(followed, applied)
        if view == 'dots':
            payload['dots'] = {'paths': [[*path, count] for path, count in followed.paths.items()]}
        elif view == 'matrix':
            first = number_parameter('from', followed.baseline_wave if followed.baseline_wave < 4 else 3)
            payload['matrix'] = matrix_block(trajectories.matrix(followed, first, number_parameter('to', first + 1)))
        else:
            payload['flows'] = [
                [flow.from_wave, flow.source, flow.target, flow.count] for flow in trajectories.flows(followed)
            ]
        return jsonify(payload)

    @blueprint.get('/trajectories/people')
    def people() -> Response:
        cohort, _, followed = built()
        at = at_parameter()
        pid = number_parameter('pid', None)
        page = number_parameter('page', 1)
        found = trajectories.members(followed, cohort, at, pid, PAGE_SIZE, (page - 1) * PAGE_SIZE)
        pages = max(1, -(-found.total // PAGE_SIZE))
        if page > pages:
            page = pages
            found = trajectories.members(followed, cohort, at, pid, PAGE_SIZE, (page - 1) * PAGE_SIZE)
        rows = [[member, list(states)] for member, states in trajectories.state_paths(followed, found)]
        return jsonify({'total': found.total, 'page': page, 'pages': pages, 'people': rows})

    @blueprint.get('/trajectories.csv')
    def export() -> Response:
        cohort, _, followed = built()
        keys = [state.key for state in followed.space.states]
        labels = [state_label(state) for state in followed.space.states]
        found = trajectories.members(followed, cohort, {}, None, None, 0)
        paths = trajectories.state_paths(followed, found)

        def rows() -> Iterator[str]:
            yield '﻿'
            stream = io.StringIO()
            writer = csv.writer(stream)
            writer.writerow(['baseline_wave', 'pid', 'wave', 'state', 'state_label'])
            yield drain(stream)
            for member, states in paths:
                for wave, index in enumerate(states, start=1):
                    writer.writerow([followed.baseline_wave, member, wave, keys[index], labels[index]])
                yield drain(stream)

        response = Response(rows(), mimetype='text/csv')
        name = f'nids-baseline-wave-{followed.baseline_wave}-{followed.concept}-trajectories.csv'
        response.headers['Content-Disposition'] = f'attachment; filename={name}'
        response.headers['Cache-Control'] = 'no-store'
        return response

    @blueprint.errorhandler(InvalidTrajectory)
    def invalid_trajectory(error: InvalidTrajectory) -> tuple[Response, int]:
        return jsonify({'error': {'status': 400, 'message': str(error)}}), 400

    @blueprint.errorhandler(ConceptNotFound)
    def concept_not_found(error: ConceptNotFound) -> tuple[Response, int]:
        message = f'No concept is called {error.args[0]!r}.'
        return jsonify({'error': {'status': 404, 'message': message}}), 404

    return blueprint


def drain(stream: io.StringIO) -> str:
    text = stream.getvalue()
    stream.seek(0)
    stream.truncate(0)
    return text


def concept_parameter() -> tuple[str, Binning | None]:
    """`t=<concept>[:bins=fixed|baseline|wave]`."""
    key, colon, option = request.args.get('t', DEFAULT_CONCEPT).partition(':')
    if not key:
        abort(400, description='Choose a concept to follow, as t=<concept>.')
    if not colon:
        return key, None
    name, equals, mode = option.partition('=')
    if name != 'bins' or not equals:
        abort(400, description='After the concept, only bins=fixed, bins=baseline or bins=wave is understood.')
    try:
        return key, Binning(mode)
    except ValueError:
        abort(400, description=f'Choose bins={", ".join(binning.value for binning in Binning)}.')


def at_parameter() -> dict[int, str]:
    """Each `at=<wave>:<state key>`; the states are ANDed, so a wave can appear once."""
    at: dict[int, str] = {}
    for text in request.args.getlist('at'):
        wave, colon, state = text.partition(':')
        if not colon or not state or not wave.isascii() or not wave.isdecimal():
            abort(400, description=f'Choose people as at=<wave>:<state key>, not at={text}.')
        if int(wave) in at:
            abort(400, description=f'Choose one state for wave {wave}.')
        at[int(wave)] = state
    return at


def number_parameter[Default: int | None](name: str, default: Default) -> int | Default:
    text = request.args.get(name)
    if text is None:
        return default
    if not text.isascii() or not text.isdecimal() or not 1 <= int(text) <= 2**53 - 1:
        abort(400, description=f'{name} must be a positive whole number.')
    return int(text)


def state_label(state: TrajectoryState) -> str:
    return state.label if state.label is not None else TRAJECTORY_STATE_LABELS[state.key]


def whole(value: float | None) -> float | int | None:
    return int(value) if value is not None and value.is_integer() else value


def state_json(state: TrajectoryState) -> dict[str, object]:
    payload: dict[str, object] = {'key': state.key, 'kind': state.kind.value}
    if state.label is not None:
        payload['label'] = state.label
    if state.bounds:
        payload['bounds'] = [None if wave is None else [whole(wave[0]), whole(wave[1])] for wave in state.bounds]
    if state.kind is StateKind.OTHER:
        payload['members'] = list(state.members)
    return payload


def header(followed: Trajectory, applied: AppliedFilters) -> dict[str, object]:
    return {
        'concept': followed.concept,
        'binning': followed.binning.value if followed.binning else None,
        'baseline_wave': followed.baseline_wave,
        'size': followed.size,
        'filters': list(applied.filters),
        'warnings': list(applied.warnings),
        'states': [state_json(state) for state in followed.space.states],
        'waves': [
            {
                'wave': counts.wave,
                'counts': list(counts.counts),
                'missing': {reason.value: count for reason, count in counts.missing.items()},
            }
            for counts in followed.waves
        ],
    }


def matrix_block(found: TransitionMatrix) -> dict[str, object]:
    return {
        'from': found.from_wave,
        'to': found.to_wave,
        'counts': [list(row) for row in found.counts],
        'row_percent': [list(row) for row in found.row_percent],
    }
