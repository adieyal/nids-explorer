"""Graphviz geometry for browser-rendered family cards, without repeated labels (moved from legacy `layout.py`)."""

from __future__ import annotations

from dataclasses import dataclass
import re
import xml.etree.ElementTree as ET

from .family import LinkKind

SVG = '{http://www.w3.org/2000/svg}'
NUMBER = re.compile(r'[-+]?(?:\d*\.\d+|\d+\.?)(?:[eE][-+]?\d+)?')


@dataclass(frozen=True)
class LayoutNode:
    pid: int
    x: float
    y: float
    width: float
    height: float


@dataclass(frozen=True)
class LayoutLink:
    kind: LinkKind
    source: int
    target: int
    path: str
    label_x: float | None
    label_y: float | None


@dataclass(frozen=True)
class FamilyLayout:
    width: float
    height: float
    transform: str
    nodes: tuple[LayoutNode, ...]
    links: tuple[LayoutLink, ...]


EMPTY_LAYOUT = FamilyLayout(0, 0, '', (), ())


def family_layout(svg: str) -> FamilyLayout:
    """Extract positions and curves from the application's trusted, annotated Graphviz SVG."""
    if not svg:
        return EMPTY_LAYOUT
    root = ET.fromstring(svg)
    viewbox = tuple(float(value) for value in root.attrib['viewBox'].split())
    graph = root.find(f'{SVG}g')
    if graph is None:
        raise ValueError('Graphviz family output has no graph group.')
    nodes: list[LayoutNode] = []
    links: list[LayoutLink] = []
    for element in graph:
        if 'data-person-id' in element.attrib:
            path = element.find(f'.//{SVG}path')
            if path is None:
                raise ValueError('Graphviz family card has no outline.')
            coordinates = tuple(float(value) for value in NUMBER.findall(path.attrib['d']))
            xs, ys = coordinates[::2], coordinates[1::2]
            nodes.append(
                LayoutNode(
                    int(element.attrib['data-person-id']), min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)
                )
            )
        elif 'data-source' in element.attrib:
            path = element.find(f'.//{SVG}path')
            if path is None:
                raise ValueError('Graphviz family relationship has no curve.')
            label = element.find(f'.//{SVG}text')
            links.append(
                LayoutLink(
                    LinkKind(element.attrib['data-kind']),
                    int(element.attrib['data-source']),
                    int(element.attrib['data-target']),
                    path.attrib['d'],
                    float(label.attrib['x']) if label is not None else None,
                    float(label.attrib['y']) if label is not None else None,
                )
            )
    return FamilyLayout(viewbox[2], viewbox[3], graph.attrib.get('transform', ''), tuple(nodes), tuple(links))
