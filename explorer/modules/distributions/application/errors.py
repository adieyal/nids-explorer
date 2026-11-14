from __future__ import annotations

from explorer.modules.concepts import WeightKind

PANEL_ON_ONE_WAVE = (
    "Panel weights follow the wave-1 population across waves and don't apply to a single-wave view. "
    'Use cross-sectional weights.'
)


class InvalidStateRequest(ValueError):
    """The concepts or the state asked for can't be counted by state."""


class WeightsUnavailable(ValueError):
    """The kind of weight doesn't apply to a single-wave view (ADR 0020); `message` says why."""

    def __init__(self, kind: WeightKind, wave: int) -> None:
        super().__init__(PANEL_ON_ONE_WAVE)
        self.kind = kind
        self.wave = wave
        self.message = PANEL_ON_ONE_WAVE
