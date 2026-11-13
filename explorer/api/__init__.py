"""Flask JSON routes that use only module facades (docs/ARCHITECTURE.md, Delivery)."""

from .trajectories import TRAJECTORY_STATE_LABELS, trajectories_blueprint
from .views import view_routes

__all__ = ['TRAJECTORY_STATE_LABELS', 'trajectories_blueprint', 'view_routes']
