"""Survey-weight parameter, `weighting` block and errors (docs/design/phase7.md §2.5, ADR 0020).

`weights=cs|panel` on a route that applies it; absent means unweighted. A weight that does not describe the view is a
400 `weights_unavailable` that says why, never a silent switch to another weight.
"""

from __future__ import annotations

from typing import Protocol

from flask import Blueprint, Request, Response

from explorer.modules.concepts import Entity, WeightKind, WeightUnavailable
from explorer.modules.distributions import WeightsUnavailable as DistributionsWeightsUnavailable
from explorer.modules.trajectories import WeightsUnavailable as TrajectoriesWeightsUnavailable

from .scope import error_response

WEIGHTS = 'weights'


class InvalidWeights(ValueError):
    """`weights` is neither `cs` nor `panel`."""


class Weighted(Protocol):
    """How an estimate was weighted: the `Weighting` of `distributions` and of `trajectories` have these fields."""

    @property
    def kind(self) -> WeightKind: ...

    @property
    def concept(self) -> str: ...

    @property
    def wave(self) -> int: ...

    @property
    def covered(self) -> int: ...

    @property
    def uncovered(self) -> int: ...

    @property
    def population(self) -> int: ...


def weight_parameter(request: Request) -> WeightKind | None:
    """The weight asked for; None when `weights` is absent. Raises `InvalidWeights` for any other value."""
    text = request.args.get(WEIGHTS)
    if text is None:
        return None
    try:
        return WeightKind(text)
    except ValueError:
        raise InvalidWeights('weights must be cs or panel') from None


def unit_name(unit: Entity) -> str:
    return 'households' if unit is Entity.HOUSEHOLD else 'people'


def weighting_json(weighting: Weighted | None, unit: Entity) -> dict[str, object] | None:
    """The `weighting` block, with the unit its `covered`, `uncovered` and `population` count; None when unweighted."""
    if weighting is None:
        return None
    return {
        'kind': weighting.kind.value,
        'concept': weighting.concept,
        'wave': weighting.wave,
        'unit': unit_name(unit),
        'covered': weighting.covered,
        'uncovered': weighting.uncovered,
        'population': weighting.population,
    }


def weights_errors() -> Blueprint:
    """App-wide handlers for the errors any weighted route can raise."""
    errors = Blueprint('weights_errors', __name__)

    @errors.app_errorhandler(InvalidWeights)
    def invalid_weights(error: InvalidWeights) -> tuple[Response, int]:
        return error_response(400, 'invalid_request', str(error)), 400

    @errors.app_errorhandler(DistributionsWeightsUnavailable)
    def single_wave(error: DistributionsWeightsUnavailable) -> tuple[Response, int]:
        return error_response(400, 'weights_unavailable', error.message), 400

    @errors.app_errorhandler(TrajectoriesWeightsUnavailable)
    def followed(error: TrajectoriesWeightsUnavailable) -> tuple[Response, int]:
        return error_response(400, 'weights_unavailable', str(error)), 400

    @errors.app_errorhandler(WeightUnavailable)
    def without_source(error: WeightUnavailable) -> tuple[Response, int]:
        return error_response(400, 'weights_unavailable', str(error)), 400

    return errors
