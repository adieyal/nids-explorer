"""The family graph as Graphviz DOT, and the rendered SVG annotated for the browser (moved from legacy `family_svg`).

The SVG between the two comes from a `DiagramRenderer`. All labels are quoted as plain DOT strings. Without `urls` the
cards carry no links.
"""

from __future__ import annotations

from collections.abc import Mapping
from html import escape
import json
import xml.etree.ElementTree as ET

from .family import FamilyGraph, LinkKind

SVG_NAMESPACE = 'http://www.w3.org/2000/svg'
XLINK_NAMESPACE = 'http://www.w3.org/1999/xlink'
LINK_COLOURS = {
    LinkKind.MOTHER: '#17634f',
    LinkKind.FATHER: '#39779a',
    LinkKind.MARRIED: '#9b4a75',
    LinkKind.COHABITING: '#9b4a75',
    LinkKind.PARTNER: '#8c7138',
    LinkKind.HEAD: '#87958a',
}
PARTNER_KINDS = (LinkKind.MARRIED, LinkKind.COHABITING, LinkKind.PARTNER)


def quoted(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def family_dot(graph: FamilyGraph, urls: Mapping[int, str] | None = None, focus: int | None = None) -> str:
    """The DOT source of `graph`: a card per person (linked through `urls` when indexed, outlined when `focus`) and
    an edge per link."""
    lines = [
        'digraph family {',
        'graph [rankdir=TB, bgcolor="transparent", nodesep=.25, ranksep=.5, pad=.18];',
        'node [shape=box, style="rounded,filled", fontname="Arial", fontsize=12, margin=".1,.07", color="#b5c5ba", '
        'fillcolor="#f3f7f2", fontcolor="#203e31"];',
        'edge [fontname="Arial", fontsize=10, arrowsize=.7, penwidth=1.7];',
    ]
    for node in graph.nodes:
        symbol = {'Male': '♂', 'Female': '♀'}.get(node.gender, '◇')
        heading = str(node.pid)
        description = [f'Person {node.pid}']
        rows = []
        if node.in_roster:
            heading += ' · ' + (f'{node.age}y' if node.age is not None else '—')
            description.append(
                (f'{node.age} years' if node.age is not None else 'Age not recorded') + ' · ' + node.gender
            )
            description.extend(
                [
                    node.head_role,
                    node.residency if node.in_selection else 'Roster-listed · outside current filter',
                    'Marital: ' + node.marital_status,
                ]
            )
            rows.append(f'<TR><TD><FONT POINT-SIZE="11">{escape(node.head_role)}</FONT></TD></TR>')
            residency = 'Non-resident' if node.residency == 'Roster: No' else node.residency
            if not node.in_selection:
                residency = 'Outside current filter'
            status = residency
            if node.marital_status != 'Not recorded':
                status += ' · ' + node.marital_status
            rows.append(f'<TR><TD><FONT POINT-SIZE="10" COLOR="#586d60">{escape(status)}</FONT></TD></TR>')
        else:
            description.append(node.residency)
            rows.append('<TR><TD><FONT POINT-SIZE="10" COLOR="#586d60">Outside roster</FONT></TD></TR>')
        label = (
            '<TABLE BORDER="0" CELLBORDER="0" CELLSPACING="0" CELLPADDING="1"><TR><TD><FONT POINT-SIZE="16">'
            + symbol
            + '</FONT> <B>'
            + escape(heading)
            + '</B></TD></TR>'
            + ''.join(rows)
            + '</TABLE>'
        )
        attributes = [f'label=<{label}>', f'tooltip={quoted("; ".join(description))}', f'id="family-person-{node.pid}"']
        if not node.in_selection:
            attributes.extend(['style="rounded,dashed,filled"', 'fillcolor="#faf9f4"'])
        if node.pid == focus:
            attributes.extend(['color="#17634f"', 'penwidth=2.5', 'fillcolor="#e0efe5"'])
        if node.indexed and urls is not None:
            attributes.append('URL=' + quoted(escape(urls[node.pid], quote=True)))
        lines.append(f'p{node.pid} [{", ".join(attributes)}];')
    for edge in graph.links:
        colour = LINK_COLOURS[edge.kind]
        attributes = [
            f'label={quoted(edge.label)}',
            f'color="{colour}"',
            f'fontcolor="{colour}"',
            f'id="family-link-{edge.kind.value}-{edge.source}-{edge.target}"',
            'tooltip=' + quoted('; '.join(f'{r.person}: {r.field} = {r.raw}' for r in edge.evidence)),
        ]
        if edge.kind in PARTNER_KINDS:
            attributes.extend(['dir=none', 'penwidth=2.4'])
            if edge.kind != LinkKind.MARRIED:
                attributes.append('style=dashed')
        elif edge.kind == LinkKind.HEAD:
            attributes.extend(['style=dotted', 'dir=none'])
        if edge.generations is None:
            attributes.append('constraint=false')
        elif edge.generations == 0:
            attributes.append('constraint=false')
            lines.append(f'{{rank=same; p{edge.source}; p{edge.target};}}')
        else:
            attributes.append(f'minlen={edge.generations}')
        lines.append(f'p{edge.source} -> p{edge.target} [{", ".join(attributes)}];')
    lines.append('}')
    return '\n'.join(lines)


def annotate_svg(svg: str, graph: FamilyGraph, urls: Mapping[int, str] | None = None) -> str:
    """Graphviz's SVG of `family_dot(graph, urls)` with person and link identity as data attributes, accessible
    links, and its point sizes read as CSS pixels."""
    ET.register_namespace('', SVG_NAMESPACE)
    ET.register_namespace('xlink', XLINK_NAMESPACE)
    root = ET.fromstring(svg)
    root.set('role', 'group')
    root.set('aria-label', 'Recorded household parent, child and partner relationships')
    for node in graph.nodes:
        element = root.find(f'.//*[@id="family-person-{node.pid}"]')
        if element is not None:
            element.set('data-person-id', str(node.pid))
            element.set('data-roster-member', 'true' if node.in_roster and node.in_selection else 'false')
    for edge in graph.links:
        element = root.find(f'.//*[@id="family-link-{edge.kind.value}-{edge.source}-{edge.target}"]')
        if element is not None:
            element.set('data-source', str(edge.source))
            element.set('data-target', str(edge.target))
            element.set('data-kind', edge.kind.value)
            element.set('data-label', edge.label)
    names = {url: f'Open person {pid} history' for pid, url in (urls or {}).items()}
    descriptions = (
        {}
        if urls is None
        else {
            urls[node.pid]: f'{node.gender}; '
            + (f'{node.age} years' if node.age is not None else 'Age not recorded')
            + f'; {node.head_role}; {node.residency}; Marital: {node.marital_status}'
            for node in graph.nodes
            if node.pid in urls
        }
    )
    for anchor in root.iter(f'{{{SVG_NAMESPACE}}}a'):
        href = anchor.attrib.get(f'{{{XLINK_NAMESPACE}}}href')
        if href:
            anchor.set('href', href)
            anchor.set('role', 'link')
            anchor.set('tabindex', '0')
            anchor.set('aria-label', names.get(href, 'Open person history'))
            if href in descriptions:
                anchor.set('aria-description', descriptions[href])
    # Graphviz's points are more useful as CSS pixels for readable, scrollable cards.
    for dimension in ('width', 'height'):
        root.set(dimension, root.attrib[dimension].removesuffix('pt'))
    return ET.tostring(root, encoding='unicode')
