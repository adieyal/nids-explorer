"""Kinship domain (docs/design/phase6.md §4.1, §7.1, §14): co-residence, family graph notes, DOT and layout."""

from __future__ import annotations

from dataclasses import asdict
import json
import unittest
import xml.etree.ElementTree as ET

from explorer.modules.kinship import (
    Coresidence,
    FamilyGraph,
    FamilyLayout,
    FamilyLink,
    FamilyNode,
    LayoutLink,
    LayoutNode,
    LinkKind,
    Relative,
    RelativeLink,
    RosterRow,
    annotate_svg,
    build_family_graph,
    coresidence,
    family_dot,
    family_layout,
)
from explorer.modules.kinship.domain.family import LABELLED_FIELDS

SVG = 'http://www.w3.org/2000/svg'
XLINK = 'http://www.w3.org/1999/xlink'
NO_LABELS = {field: {} for field in LABELLED_FIELDS}


def link(
    relative: Relative = Relative.MOTHER,
    *,
    pid: int | None = None,
    roster_code: int | None = None,
    hhid: int | None = None,
    deceased: bool = False,
) -> RelativeLink:
    return RelativeLink(relative, pid, roster_code, hhid, deceased, 'individual_derived.best_mthpid')


def row(pid: int, **fields: int | None) -> RosterRow:
    values: dict[str, int | None] = {name: None for name in RosterRow.__dataclass_fields__ if name != 'pid'}
    values['r_pres'] = 1
    values.update(fields)
    return RosterRow(pid, **values)


class CoresidenceTests(unittest.TestCase):
    """Every row of §4.1's table."""

    def test_person_not_resident_is_no_record(self) -> None:
        self.assertEqual(coresidence(None, link(pid=2, hhid=10)), 'no_record')
        self.assertEqual(coresidence(None, None), 'no_record')

    def test_linked_relative(self) -> None:
        self.assertEqual(coresidence(10, link(pid=2, hhid=10)), Coresidence.CO_RESIDENT)
        self.assertEqual(coresidence(10, link(pid=2, hhid=11)), Coresidence.IN_OTHER_HOUSEHOLD)
        self.assertEqual(coresidence(10, link(pid=2, deceased=True)), Coresidence.DECEASED)
        self.assertEqual(coresidence(10, link(pid=2)), Coresidence.ABSENT)

    def test_roster_codes_without_a_linked_relative(self) -> None:
        for relative in (Relative.MOTHER, Relative.FATHER):
            self.assertEqual(coresidence(10, link(relative, roster_code=77)), Coresidence.ABSENT)
            self.assertEqual(coresidence(10, link(relative, roster_code=44)), Coresidence.DECEASED)
            self.assertEqual(coresidence(10, link(relative, roster_code=66)), 'missing_code')
            self.assertEqual(coresidence(10, link(relative, roster_code=0)), 'missing_code')
        partner = Relative.PARTNER
        self.assertEqual(coresidence(10, link(partner, roster_code=66)), Coresidence.ABSENT)
        self.assertEqual(coresidence(10, link(partner, roster_code=77)), Coresidence.ABSENT)
        self.assertEqual(coresidence(10, link(partner, roster_code=44)), Coresidence.DECEASED)
        self.assertEqual(coresidence(10, link(partner, roster_code=0)), Coresidence.NO_PARTNER)

    def test_anything_else_is_missing_code(self) -> None:
        self.assertEqual(coresidence(10, None), 'missing_code')
        self.assertEqual(coresidence(10, link(roster_code=-9)), 'missing_code')
        self.assertEqual(coresidence(10, link()), 'missing_code')


class FamilyGraphTests(unittest.TestCase):
    def test_self_links_are_noted_and_omitted(self) -> None:
        graph = build_family_graph(1, (row(5, r_relhead=1, best_mthpid=5, r_parhpid=5),), NO_LABELS, frozenset())
        self.assertEqual(graph.links, ())
        self.assertIn('Person 5 is recorded as their own mother; this self-link is omitted.', graph.notes)
        self.assertIn('Person 5 is recorded as their own partner; this self-link is omitted.', graph.notes)

    def test_conflicting_parent_ids_keep_both_links(self) -> None:
        graph = build_family_graph(1, (row(5, r_relhead=1, best_mthpid=101, r_mthpid=102),), NO_LABELS, frozenset())
        mothers = {edge.source for edge in graph.links if edge.kind is LinkKind.MOTHER}
        self.assertEqual(mothers, {101, 102})
        self.assertIn(
            'Person 5 has different mother IDs in the roster and derived file; both recorded links are shown.',
            graph.notes,
        )
        outside = next(node for node in graph.nodes if node.pid == 101)
        self.assertFalse(outside.in_roster)
        self.assertFalse(outside.indexed)

    def test_no_unique_head_is_noted(self) -> None:
        for codes in ((2, 2), (1, 1)):  # no head, two heads
            rows = tuple(row(pid, r_relhead=code) for pid, code in zip((5, 6), codes, strict=True))
            graph = build_family_graph(1, rows, NO_LABELS, frozenset())
            self.assertIn(
                'No unique resident head is recorded; relationships to the head are not attached to an assumed person.',
                graph.notes,
            )
            self.assertFalse(any(edge.kind is LinkKind.HEAD for edge in graph.links))

    def test_head_roles_attach_isolated_relatives(self) -> None:
        graph = build_family_graph(1, (row(5, r_relhead=1), row(6, r_relhead=13)), NO_LABELS, frozenset())
        (edge,) = graph.links
        self.assertEqual((edge.source, edge.target, edge.kind, edge.generations), (5, 6, LinkKind.HEAD, 2))
        self.assertEqual(edge.evidence[0].field, 'household_membership.r_relhead')

    def test_differing_marital_statuses_are_not_assumed_marriage(self) -> None:
        rows = (row(5, r_relhead=1, r_parhpid=106, r_marstt=1), row(106, r_relhead=3, r_parhpid=5, r_marstt=2))
        graph = build_family_graph(1, rows, NO_LABELS, frozenset())
        (pair,) = [edge for edge in graph.links if edge.kind is not LinkKind.HEAD]
        self.assertEqual(pair.kind, LinkKind.PARTNER)
        self.assertTrue(any('differing marital statuses' in note for note in graph.notes))

    def test_labels_and_indexed_relatives(self) -> None:
        labels = {**NO_LABELS, ('household_membership', 'r_mthpid'): {77: 'Absent'}}
        graph = build_family_graph(1, (row(5, r_relhead=1, r_mthpid=77, best_fthpid=900),), labels, frozenset({900}))
        absent = next(reading for reading in graph.readings if reading.field == 'household_membership.r_mthpid')
        self.assertEqual((absent.raw, absent.relationship.pid, absent.relationship.label), ('77', None, 'Absent'))
        father = next(reading for reading in graph.readings if reading.field == 'individual_derived.best_fthpid')
        self.assertEqual((father.relationship.pid, father.relationship.indexed), (900, True))
        self.assertTrue(next(node for node in graph.nodes if node.pid == 900).indexed)

    def test_residents_only_keeps_non_residents_outside_the_selection(self) -> None:
        rows = (row(5, r_relhead=1), row(6, r_pres=2, r_relhead=4, best_mthpid=5))
        residents = build_family_graph(1, rows, NO_LABELS, frozenset())
        everyone = build_family_graph(1, rows, NO_LABELS, frozenset(), residents_only=False)
        self.assertEqual([node.pid for node in residents.nodes], [5])
        self.assertEqual([(node.pid, node.in_selection) for node in everyone.nodes], [(5, True), (6, True)])


class DiagramTests(unittest.TestCase):
    def test_family_dot_escapes_labels_and_urls(self) -> None:
        node = FamilyNode(
            1, 20, 'Female', 'Resident', '<script>alert("x")</script> & relative', 'Not recorded', True, True, True
        )
        dot = family_dot(FamilyGraph((node,), (), (), ()), {1: '/people/1?wave=4&from_household=2'})
        label = next(line for line in dot.splitlines() if line.startswith('p1 [')).split('tooltip=')[0]
        self.assertNotIn('<script>', label)
        self.assertIn('&lt;script&gt;alert(&quot;x&quot;)&lt;/script&gt; &amp; relative', label)
        self.assertIn('tooltip="Person 1; 20 years · Female; <script>alert(\\"x\\")</script> & relative;', dot)
        self.assertIn('URL="/people/1?wave=4&amp;from_household=2"', dot)

    def test_family_dot_marks_focus_and_partner_links(self) -> None:
        people = tuple(FamilyNode(pid, 30, 'Male', 'Resident', 'Head', 'Married', True, True, True) for pid in (1, 2))
        graph = FamilyGraph(people, (FamilyLink(1, 2, LinkKind.COHABITING, 'Living together', (), 0),), (), ())
        dot = family_dot(graph, focus=2)
        self.assertIn('{rank=same; p1; p2;}', dot)
        self.assertIn('style=dashed', dot)
        self.assertIn('penwidth=2.5', next(line for line in dot.splitlines() if line.startswith('p2 [')))
        self.assertNotIn('URL=', dot)

    def test_annotate_svg_adds_identity_and_accessible_links(self) -> None:
        node = FamilyNode(1, 20, 'Female', 'Resident', 'Head', 'Not recorded', True, True, True)
        graph = FamilyGraph((node,), (FamilyLink(1, 1, LinkKind.MOTHER, 'Mother', ()),), (), ())
        svg = (
            f'<svg xmlns="{SVG}" xmlns:xlink="{XLINK}" width="10pt" height="20pt"><g>'
            f'<g id="family-person-1"><a xlink:href="/people/1"><path d="M0,0"/></a></g>'
            f'<g id="family-link-mother-1-1"><path d="M0,0"/></g></g></svg>'
        )
        root = ET.fromstring(annotate_svg(svg, graph, {1: '/people/1'}))
        self.assertEqual((root.attrib['width'], root.attrib['height'], root.attrib['role']), ('10', '20', 'group'))
        person = root.find('.//*[@id="family-person-1"]')
        assert person is not None
        self.assertEqual((person.attrib['data-person-id'], person.attrib['data-roster-member']), ('1', 'true'))
        anchor = root.find(f'.//{{{SVG}}}a')
        assert anchor is not None
        self.assertEqual(anchor.attrib['href'], '/people/1')
        self.assertEqual(anchor.attrib['aria-label'], 'Open person 1 history')
        self.assertEqual(anchor.attrib['aria-description'], 'Female; 20 years; Head; Resident; Marital: Not recorded')
        edge = root.find('.//*[@id="family-link-mother-1-1"]')
        assert edge is not None
        self.assertEqual(edge.attrib['data-kind'], 'mother')


class LayoutTests(unittest.TestCase):
    def test_extracts_round_card_bounds_and_relationship_curve(self) -> None:
        svg = f'''<svg xmlns="{SVG}" viewBox="0 0 150.5 90.25">
        <g transform="translate(10 80)">
          <g data-person-id="10"><path d="M12,-57C6,-57 0,-51 0,-45L0,-12C0,-6 6,0 12,0L92,0C98,0 104,-6 104,-12L104,-45C104,-51 98,-57 92,-57Z"/><text>Repeated metadata must not travel</text></g>
          <g data-source="10" data-target="11" data-kind="mother"><path d="M50,-10 C50,-8 60,-4 60,0"/><text x="70.5" y="-4.25">Mother</text></g>
        </g></svg>'''  # noqa: E501
        actual = family_layout(svg)
        expected = FamilyLayout(
            150.5,
            90.25,
            'translate(10 80)',
            (LayoutNode(10, 0, -57, 104, 57),),
            (LayoutLink(LinkKind.MOTHER, 10, 11, 'M50,-10 C50,-8 60,-4 60,0', 70.5, -4.25),),
        )
        self.assertEqual(actual, expected)
        self.assertNotIn('Repeated metadata', json.dumps(asdict(actual)))
        self.assertNotIn('Mother', json.dumps(asdict(actual)))

    def test_empty_svg_has_no_geometry(self) -> None:
        self.assertEqual(family_layout(''), FamilyLayout(0, 0, '', (), ()))


if __name__ == '__main__':
    unittest.main()
