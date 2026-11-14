"""Flask JSON routes that use only module facades (docs/ARCHITECTURE.md, Delivery)."""

from .cohorts import cohort_routes
from .concepts import concept_routes
from .kinship import kinship_routes
from .quality import flag_json, quality_routes
from .rules import rule_routes
from .scope import COHORT, VERSUS, Scope, ref_json, scope, scope_errors
from .search import search_routes
from .trajectories import TRAJECTORY_STATE_LABELS, Versus, trajectories_blueprint
from .views import view_routes
from .weights import unit_name, weight_parameter, weighting_json, weights_errors

__all__ = [
    'COHORT',
    'TRAJECTORY_STATE_LABELS',
    'VERSUS',
    'Scope',
    'Versus',
    'cohort_routes',
    'concept_routes',
    'flag_json',
    'kinship_routes',
    'quality_routes',
    'ref_json',
    'rule_routes',
    'scope',
    'scope_errors',
    'search_routes',
    'trajectories_blueprint',
    'unit_name',
    'view_routes',
    'weight_parameter',
    'weighting_json',
    'weights_errors',
]
