"""Quality: the data-quality flag catalogue and its built-in evaluator, until phase 5's rule engine replaces the
evaluator (ADR 0022)."""

from .application.dtos import FlagCount, FlagPage, PersonFlag
from .application.ports import ConceptReadings
from .domain.flags import FLAGS, Flag, PairTest, RankDecrease, StateDiffers, UnknownFlag, ValueDiffers
from .facade import QualityFacade

__all__ = [
    'FLAGS',
    'ConceptReadings',
    'Flag',
    'FlagCount',
    'FlagPage',
    'PairTest',
    'PersonFlag',
    'QualityFacade',
    'RankDecrease',
    'StateDiffers',
    'UnknownFlag',
    'ValueDiffers',
]
