"""Flask JSON routes that use only module facades (docs/ARCHITECTURE.md, Delivery)."""

from .cohorts import cohort_routes
from .scope import COHORT, Scope, ref_json, scope, scope_errors
from .trajectories import TRAJECTORY_STATE_LABELS, trajectories_blueprint
from .views import view_routes

__all__ = [
    'COHORT',
    'TRAJECTORY_STATE_LABELS',
    'Scope',
    'cohort_routes',
    'ref_json',
    'scope',
    'scope_errors',
    'trajectories_blueprint',
    'view_routes',
]
