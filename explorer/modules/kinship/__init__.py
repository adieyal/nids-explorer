"""Kinship: a person's relatives across households, and the household family graph with its diagram layout."""

from .application.dtos import PersonRelatives, RelativeEntry, WaveRelatives
from .application.errors import PersonNotFound
from .application.ports import DiagramRenderer, RelativesReader, RosterReader
from .domain.diagram import annotate_svg, family_dot
from .domain.family import (
    Evidence,
    FamilyGraph,
    FamilyLink,
    FamilyNode,
    LinkKind,
    Marriage,
    Relationship,
    RosterRow,
    build_family_graph,
)
from .domain.layout import FamilyLayout, LayoutLink, LayoutNode, family_layout
from .domain.relatives import Coresidence, Relative, RelativeLink, coresidence
from .facade import KinshipFacade

__all__ = [
    'Coresidence',
    'DiagramRenderer',
    'Evidence',
    'FamilyGraph',
    'FamilyLayout',
    'FamilyLink',
    'FamilyNode',
    'KinshipFacade',
    'LayoutLink',
    'LayoutNode',
    'LinkKind',
    'Marriage',
    'PersonNotFound',
    'PersonRelatives',
    'Relationship',
    'Relative',
    'RelativeEntry',
    'RelativeLink',
    'RelativesReader',
    'RosterReader',
    'RosterRow',
    'WaveRelatives',
    'annotate_svg',
    'build_family_graph',
    'coresidence',
    'family_dot',
    'family_layout',
]
