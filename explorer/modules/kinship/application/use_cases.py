from __future__ import annotations

from ..domain.diagram import annotate_svg, family_dot
from ..domain.family import LABELLED_FIELDS, FamilyGraph, build_family_graph, linked_pids
from ..domain.layout import EMPTY_LAYOUT, FamilyLayout, family_layout
from ..domain.relatives import Coresidence, RelativeLink, coresidence
from .dtos import PersonRelatives, RelativeEntry, WaveRelatives
from .errors import PersonNotFound
from .ports import DiagramRenderer, RelativesReader, RosterReader


def household_family(roster: RosterReader, wave: int, hhid: int, residents_only: bool) -> FamilyGraph:
    rows = roster.roster(wave, hhid)
    labels = {(module, field): roster.labels(wave, module, field) for module, field in LABELLED_FIELDS}
    return build_family_graph(wave, rows, labels, roster.indexed(linked_pids(rows)), residents_only)


def household_layout(renderer: DiagramRenderer, graph: FamilyGraph) -> FamilyLayout:
    """Geometry depends only on the graph: links and the focused person change styling, not positions."""
    if not graph.nodes:
        return EMPTY_LAYOUT
    return family_layout(annotate_svg(renderer.svg(family_dot(graph)), graph))


def relatives(reader: RelativesReader, roster: RosterReader, pid: int) -> PersonRelatives:
    waves = reader.relatives(pid)
    if not waves:
        raise PersonNotFound(f'Person {pid} has no record in any wave.')
    indexed = roster.indexed(frozenset(link.pid for _, _, links in waves for link in links if link.pid is not None))
    return PersonRelatives(
        pid,
        tuple(
            WaveRelatives(wave, hhid, tuple(relative_entry(hhid, link, indexed) for link in links))
            for wave, hhid, links in waves
        ),
    )


def relative_entry(person_hhid: int | None, link: RelativeLink, indexed: frozenset[int]) -> RelativeEntry:
    status = coresidence(person_hhid, link)
    pid = link.pid if link.pid in indexed else None
    if isinstance(status, Coresidence):
        return RelativeEntry(link.relative, pid, link.hhid, status, None, link.source)
    return RelativeEntry(link.relative, pid, link.hhid, None, status, link.source)
