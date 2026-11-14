"""Flask JSON routes that use only module facades (docs/ARCHITECTURE.md, Delivery)."""

from .cohorts import cohort_routes
from .kinship import kinship_routes
from .quality import flag_json, quality_routes
from .scope import COHORT, VERSUS, Scope, ref_json, scope, scope_errors
from .trajectories import TRAJECTORY_STATE_LABELS, Versus, trajectories_blueprint
from .views import view_routes

__all__ = [
    'COHORT',
    'TRAJECTORY_STATE_LABELS',
    'VERSUS',
    'Scope',
    'Versus',
    'cohort_routes',
    'flag_json',
    'kinship_routes',
    'quality_routes',
    'ref_json',
    'scope',
    'scope_errors',
    'trajectories_blueprint',
    'view_routes',
]
