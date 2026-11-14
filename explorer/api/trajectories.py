"""Trajectory routes (docs/design/phase3.md §4.2–4.4): parse the query, call the facade, serialise, map errors."""

from __future__ import annotations

from collections.abc import Callable, Iterator
import csv
from dataclasses import dataclass
import io
from typing import Protocol

from flask import Blueprint, Response, abort, jsonify, request

from explorer.modules.cohorts import CohortRef
from explorer.modules.concepts import ConceptNotFound, Entity, Tally
from explorer.modules.rules import And, Issue, RulesFacade
from explorer.modules.trajectories import (
    CLASS_ORDER,
    DEFAULT_BASELINE_CONCEPTS,
    WAVES,
    Attrition,
    AttritionClass,
    BaselineComparison,
    Binning,
    Cohort,
    Flow,
    InvalidTrajectory,
    StateKind,
    TrajectoriesFacade,
    Trajectory,
    TrajectoryState,
    TransitionMatrix,
    WeightsUnavailable,
    class_filter,
)

from .scope import ref_json
from .weights import unit_name, weight_parameter, weighting_json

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


@dataclass(frozen=True)
class Versus:
    """Side B of a comparison (docs/design/phase4.md §5): the `vs` cohort followed from side A's baseline wave and
    narrowed by the same filters, and both sides' cohorts; `a` is None for the entire dataset."""

    cohort: Cohort
    a: CohortRef | None
    b: CohortRef


type VersusResolver = Callable[[Cohort], Versus | None]


def trajectories_blueprint(
    trajectories: TrajectoriesFacade,
    resolve_cohort: CohortResolver,
    resolve_versus: VersusResolver,
    rules: RulesFacade,
) -> Blueprint:
    """`resolve_cohort` reads the request's cohort (`cohort=`, else the baseline wave and filters); `resolve_versus`
    reads side B for side A's cohort, None without `vs`; `rules` formats the attrition classes' filters."""
    blueprint = Blueprint('trajectories', __name__)

    def built() -> tuple[Cohort, AppliedFilters, Trajectory]:  # unweighted: the people and the CSV ignore `weights`
        key, binning = concept_parameter()
        cohort, applied = resolve_cohort()
        return cohort, applied, trajectories.trajectory(key, cohort, binning)

    @blueprint.get('/trajectories')
    def trajectory() -> Response:
        """With `vs`, side B follows on side A's states, bins and waves, in a `compare` block (§5.2). With `weights`,
        the wave counts, matrix and flows are estimates with their `n` (§2.5); the dots stay unweighted."""
        key, binning = concept_parameter()
        cohort, applied = resolve_cohort()
        versus = resolve_versus(cohort)
        view = request.args.get('view', 'dots')
        weight = weight_parameter(request)
        if versus is None:
            end = matrix_end(cohort) if weight is not None and view == 'matrix' else WAVES[-1]
            followed, other = trajectories.trajectory(key, cohort, binning, weight, end), None
        elif weight is not None:
            raise WeightsUnavailable('Weights do not apply to a cohort comparison; choose one cohort or no weights.')
        else:
            followed, other = trajectories.compare(key, cohort, versus.cohort, binning)
        if view not in VIEWS:
            abort(400, description=f'Choose a view: {", ".join(VIEWS)}.')

        def sides(built: Trajectory) -> dict[str, object]:
            """The fields that depend on the population, for `view`."""
            if view == 'dots':
                return {'dots': {'paths': [[*path, count] for path, count in built.paths.items()]}}
            if view == 'matrix':
                first, last = matrix_range(built.baseline_wave)
                return {'matrix': matrix_block(trajectories.matrix(built, first, last))}
            flows = trajectories.flows(built)
            return {'flows': [flow_json(flow) for flow in flows]}

        payload = {**header(followed, applied), **sides(followed)}
        if versus is not None and other is not None:
            payload['compare'] = {
                'a': None if versus.a is None else ref_json(versus.a),
                'b': ref_json(versus.b),
                'b_side': {'size': other.size, 'waves': waves_json(other), **sides(other)},
            }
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

    @blueprint.get('/attrition')
    def attrition() -> Response:
        """Who of the followed cohort drops out by wave `at` (default 4), and how they differed at the baseline on each
        `a` concept (docs/design/phase7.md §3.3)."""
        cohort, applied = resolve_cohort()
        at = number_parameter('at', 4)
        found = trajectories.attrition(
            cohort, at, request.args.getlist('a') or DEFAULT_BASELINE_CONCEPTS, weight_parameter(request)
        )
        return jsonify(
            {
                **attrition_json(found, applied),
                'class_filters': {cls.value: class_filter_text(rules, found.at, cls) for cls in CLASS_ORDER},
            }
        )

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


def matrix_range(baseline_wave: int) -> tuple[int, int]:
    """The matrix's `from` and `to` waves: from the baseline (wave 3 for a baseline of 4) to the next wave."""
    first = number_parameter('from', baseline_wave if baseline_wave < 4 else 3)
    return first, number_parameter('to', first + 1)


def matrix_end(cohort: Cohort) -> int:
    """The matrix's `to` wave, which picks a panel weight; a cohort without a baseline fails as the trajectory does."""
    return matrix_range(1 if cohort.baseline_wave is None else cohort.baseline_wave)[1]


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
    """Weighted, `size` is the population estimate, `n` the people behind it and `weighting` says how."""
    found = followed.weighting
    weighted: dict[str, object] = (
        {} if found is None else {'n': found.covered, 'weighting': weighting_json(found, Entity.PERSON)}
    )
    return {
        'concept': followed.concept,
        'binning': followed.binning.value if followed.binning else None,
        'baseline_wave': followed.baseline_wave,
        'size': followed.size if found is None else found.population,
        **weighted,
        'filters': list(applied.filters),
        'warnings': list(applied.warnings),
        'states': [state_json(state) for state in followed.space.states],
        'waves': waves_json(followed),
    }


def waves_json(followed: Trajectory) -> list[dict[str, object]]:
    """Each wave's counts; weighted, with the people behind each count and each missing reason."""
    return [
        {
            'wave': counts.wave,
            'counts': list(counts.counts),
            **({} if counts.n is None else {'n': list(counts.n)}),
            'missing': {reason.value: count for reason, count in counts.missing.items()},
            **(
                {}
                if counts.missing_n is None
                else {'missing_n': {reason.value: count for reason, count in counts.missing_n.items()}}
            ),
        }
        for counts in followed.waves
    ]


def matrix_block(found: TransitionMatrix) -> dict[str, object]:
    return {
        'from': found.from_wave,
        'to': found.to_wave,
        'counts': [list(row) for row in found.counts],
        **({} if found.n is None else {'n': [list(row) for row in found.n]}),
        'row_percent': [list(row) for row in found.row_percent],
    }


def flow_json(flow: Flow) -> list[int]:
    """`[from_wave, source, target, count]`, and the people behind a weighted count."""
    found = [flow.from_wave, flow.source, flow.target, flow.count]
    return found if flow.n is None else [*found, flow.n]


def estimate(tally: Tally) -> int:
    return round(tally.weight)


def class_filter_text(rules: RulesFacade, wave: int, cls: AttritionClass) -> str | None:
    """The `f=` text selecting the class in `wave`; None for the classes no predicate expresses."""
    condition = class_filter(wave, cls)
    return None if condition is None else rules.format_filters(And((condition,)))[0]


def attrition_json(found: Attrition, applied: AppliedFilters) -> dict[str, object]:
    """Weighted, counts are estimates and `n` fields hold the people behind them (§3.3)."""
    weighted = found.weighting is not None
    return {
        'baseline_wave': found.baseline_wave,
        'at': found.at,
        'size': estimate(found.size),
        **({'size_n': found.size.n} if weighted else {}),
        'filters': list(applied.filters),
        'weighting': weighting_json(found.weighting, Entity.PERSON),
        'classes': [cls.value for cls in CLASS_ORDER],
        'waves': [
            {
                'wave': wave.wave,
                'counts': [estimate(count) for count in wave.counts],
                **({'n': [count.n for count in wave.counts]} if weighted else {}),
            }
            for wave in found.waves
        ],
        'rate': found.rate,
        'comparisons': [comparison_json(comparison, weighted) for comparison in found.comparisons],
    }


def comparison_json(comparison: BaselineComparison, weighted: bool) -> dict[str, object]:
    return {
        'concept': comparison.concept,
        'unit': unit_name(comparison.unit),
        'rows': [
            {
                'key': row.key,
                'label': row.label,
                'retained': estimate(row.retained),
                'attrited': estimate(row.attrited),
                **({'n': [row.retained.n, row.attrited.n]} if weighted else {}),
                'rate': row.rate,
            }
            for row in comparison.rows
        ],
        'missing': [estimate(tally) for tally in comparison.missing],
        **({'missing_n': [tally.n for tally in comparison.missing]} if weighted else {}),
        'medians': None if comparison.medians is None else list(comparison.medians),
    }
