"""Flask JSON routes that use only module facades (docs/ARCHITECTURE.md, Delivery)."""

from .trajectories import TRAJECTORY_STATE_LABELS, trajectories_blueprint

__all__ = ['TRAJECTORY_STATE_LABELS', 'trajectories_blueprint']
