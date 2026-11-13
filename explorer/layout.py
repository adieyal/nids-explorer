"""Graphviz geometry for browser-rendered family cards, without repeated labels."""
from collections import OrderedDict
from dataclasses import dataclass
import re
import threading
import xml.etree.ElementTree as ET

from .data import Dataset
from .family import FamilyGraph, LinkKind, family_svg, household_family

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


def family_layout(svg: str) -> FamilyLayout:
    """Extract positions and curves from the application's trusted Graphviz SVG."""
    if not svg:
        return FamilyLayout(0, 0, '', (), ())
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
            nodes.append(LayoutNode(int(element.attrib['data-person-id']), min(xs), min(ys),
                                    max(xs)-min(xs), max(ys)-min(ys)))
        elif 'data-source' in element.attrib:
            path = element.find(f'.//{SVG}path')
            if path is None:
                raise ValueError('Graphviz family relationship has no curve.')
            label = element.find(f'.//{SVG}text')
            links.append(LayoutLink(LinkKind(element.attrib['data-kind']),
                                    int(element.attrib['data-source']), int(element.attrib['data-target']),
                                    path.attrib['d'], float(label.attrib['x']) if label is not None else None,
                                    float(label.attrib['y']) if label is not None else None))
    return FamilyLayout(viewbox[2], viewbox[3], graph.attrib.get('transform', ''), tuple(nodes), tuple(links))


class BoundedCache[K, V]:
    """A small thread-safe least-recently-used map. The survey is read-only, so entries never go stale."""

    def __init__(self, size: int) -> None:
        self._size = size
        self._items: OrderedDict[K, V] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: K) -> V | None:
        with self._lock:
            value = self._items.get(key)
            if value is not None:
                self._items.move_to_end(key)
            return value

    def put(self, key: K, value: V) -> V:
        with self._lock:
            self._items[key] = value
            self._items.move_to_end(key)
            while len(self._items) > self._size:
                self._items.popitem(last=False)
            return value


CACHE_SIZE = 512
_BY_HOUSEHOLD: BoundedCache[tuple[str, int, int, bool], tuple[FamilyGraph, FamilyLayout]] = BoundedCache(CACHE_SIZE)
_BY_GRAPH: BoundedCache[FamilyGraph, FamilyLayout] = BoundedCache(CACHE_SIZE)


def graph_layout(graph: FamilyGraph) -> FamilyLayout:
    """Geometry depends only on the graph: links and the focused person change styling, not positions.

    Equal graphs share one `dot` run, e.g. a household with no non-residents has the same graph in both residency views.
    """
    if not graph.nodes:
        return FamilyLayout(0, 0, '', (), ())
    layout = _BY_GRAPH.get(graph)
    if layout is None:
        layout = _BY_GRAPH.put(graph, family_layout(family_svg(graph)))
    return layout


def household_layout(data: Dataset, wave: int, hhid: int, residents_only: bool) -> tuple[FamilyGraph, FamilyLayout]:
    """A household's family graph and its geometry, built once per process for each (wave, hhid, residents)."""
    key = (data._path, wave, hhid, residents_only)  # the file is part of the key, as for the label cache in data.py
    cached = _BY_HOUSEHOLD.get(key)
    if cached is None:
        graph = household_family(data, wave, hhid, residents_only)
        cached = _BY_HOUSEHOLD.put(key, (graph, graph_layout(graph)))
    return cached
