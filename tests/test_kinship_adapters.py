"""Kinship adapters, Graphviz and routes on the real survey file (docs/design/phase6.md §7, §11.1, §14).

The family graph cases were moved from the legacy test_family.py and test_layout.py."""

from __future__ import annotations

from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

from explorer.app import create_app
from explorer.composition import build_kinship, connect
from explorer.modules.kinship import (
    Coresidence,
    FamilyGraph,
    FamilyLink,
    FamilyNode,
    LinkKind,
    Relative,
    annotate_svg,
    family_dot,
    family_layout,
)
from explorer.persistence.duckdb.kinship.relatives import DuckDbRelatives
from explorer.persistence.duckdb.kinship.roster import DuckDbRoster
from explorer.persistence.graphviz.renderer import GraphvizRenderer

JSON = {'Accept': 'application/json'}
SVG = '{http://www.w3.org/2000/svg}'


def render(graph: FamilyGraph, urls: dict[int, str] | None = None, focus: int | None = None) -> str:
    return annotate_svg(GraphvizRenderer().svg(family_dot(graph, urls, focus)), graph, urls)


class SurveyTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.survey = connect()
        cls.kinship = build_kinship(cls.survey)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.survey.close()


class FamilyGraphTests(SurveyTestCase):
    def test_identified_parents_marriage_and_grandchild(self) -> None:
        graph = self.kinship.household_family(4, 401818, True)
        links = {(edge.source, edge.target, edge.kind): edge for edge in graph.links}
        self.assertEqual(len(graph.nodes), 8)
        self.assertEqual(len(graph.links), 12)
        self.assertIn((313753, 313768, LinkKind.MARRIED), links)
        self.assertEqual(sum(edge.kind == LinkKind.MARRIED for edge in graph.links), 1)
        self.assertIn((313769, 630484, LinkKind.MOTHER), links)
        for child in (313769, 313770, 408748, 408760, 620376):
            self.assertIn((313753, child, LinkKind.FATHER), links)
            self.assertIn((313768, child, LinkKind.MOTHER), links)
            self.assertEqual(
                {r.field for r in links[(313768, child, LinkKind.MOTHER)].evidence},
                {'individual_derived.best_mthpid', 'household_membership.r_mthpid'},
            )
        self.assertTrue(all(edge.kind != LinkKind.HEAD for edge in graph.links))

    def test_status_codes_do_not_create_relatives_and_head_roles_are_distinct(self) -> None:
        graph = self.kinship.household_family(4, 407986, True)
        self.assertEqual({node.pid for node in graph.nodes}, {314585, 756547, 760135, 762427})
        self.assertEqual(len(graph.links), 3)
        self.assertTrue(
            all(edge.kind == LinkKind.HEAD and edge.source == 314585 and edge.generations == 2 for edge in graph.links)
        )
        self.assertTrue(all(edge.label == 'Grandchild of head' for edge in graph.links))
        self.assertTrue(any(r.raw == '44' and 'Deceased' in r.relationship.label for r in graph.readings))
        self.assertTrue(any(r.raw == '77' and r.relationship.pid is None for r in graph.readings))

    def test_head_ancestor_roles_point_from_older_generation_to_head(self) -> None:
        for hhid, relative, head in ((102620, 304862, 711905), (101077, 581023, 581080)):
            graph = self.kinship.household_family(1, hhid, True)
            self.assertTrue(
                any(
                    edge.kind == LinkKind.HEAD
                    and edge.source == relative
                    and edge.target == head
                    and edge.generations == 1
                    for edge in graph.links
                )
            )

    def test_cohabitation_and_conflicting_marital_status_are_not_assumed_marriage(self) -> None:
        cohab = self.kinship.household_family(1, 101028, True)
        conflicting = self.kinship.household_family(1, 101027, True)
        pair = next(edge for edge in cohab.links if {edge.source, edge.target} == {314552, 314564})
        self.assertEqual(pair.kind, LinkKind.COHABITING)
        pair = next(edge for edge in conflicting.links if {edge.source, edge.target} == {314508, 314540})
        self.assertEqual(pair.kind, LinkKind.PARTNER)
        self.assertTrue(any('differing marital statuses' in note for note in conflicting.notes))

    def test_nonresident_and_external_relatives_keep_boundary_labels(self) -> None:
        residents = self.kinship.household_family(4, 412804, True)
        everyone = self.kinship.household_family(4, 412804, False)
        external = self.kinship.household_family(1, 101021, True)
        father = next(node for node in residents.nodes if node.pid == 769226)
        self.assertTrue(father.in_roster)
        self.assertFalse(father.in_selection)
        self.assertTrue(next(node for node in everyone.nodes if node.pid == 769226).in_selection)
        mother = next(node for node in external.nodes if node.pid == 720007)
        self.assertFalse(mother.in_roster)
        self.assertFalse(mother.in_selection)
        self.assertIn('Outside', mother.residency)
        self.assertIn((720007, 406325), {(edge.source, edge.target) for edge in external.links})

    def test_conflicting_parent_claims_are_retained(self) -> None:
        graph = self.kinship.household_family(1, 101655, True)
        mothers = {edge.source for edge in graph.links if edge.target == 402334 and edge.kind == LinkKind.MOTHER}
        self.assertEqual(mothers, {710703, 717780})
        self.assertTrue(any('402334' in note and 'different mother IDs' in note for note in graph.notes))

    def test_head_partner_claim_is_not_lost_when_people_connect_through_children(self) -> None:
        graph = self.kinship.household_family(4, 407733, True)
        self.assertTrue(
            any(edge.kind == LinkKind.HEAD and {edge.source, edge.target} == {308521, 309044} for edge in graph.links)
        )
        self.assertFalse(
            any(
                edge.kind == LinkKind.MARRIED and {edge.source, edge.target} == {308521, 309044} for edge in graph.links
            )
        )
        self.assertTrue(any('partner-ID fields point to other people' in note for note in graph.notes))


class DiagramTests(SurveyTestCase):
    def test_svg_urls_and_source_text_are_escaped(self) -> None:
        node = FamilyNode(
            1, 20, 'Female', 'Resident', '<script>alert("x")</script> & relative', 'Not recorded', True, True, True
        )
        url = '/people/1?wave=4&from_household=2&field=a%26b'
        svg = render(FamilyGraph((node,), (), (), ()), {1: url})
        root = ET.fromstring(svg)
        self.assertEqual(root.attrib['role'], 'group')
        anchor = root.find(f'.//{SVG}a')
        assert anchor is not None
        self.assertEqual(anchor.attrib['{http://www.w3.org/1999/xlink}href'], url)
        self.assertEqual(anchor.attrib['role'], 'link')
        self.assertEqual(anchor.attrib['href'], url)
        self.assertEqual(anchor.attrib['aria-label'], 'Open person 1 history')
        self.assertNotIn('<script>', svg)
        self.assertIn('&lt;script&gt;', svg)

    def test_svg_identity_and_relationship_metadata_survive_edge_reordering(self) -> None:
        people = tuple(
            FamilyNode(pid, 20, 'Not recorded', 'Resident', 'Family', 'Not recorded', True, True, True)
            for pid in (1, 2, 3)
        )
        links = (FamilyLink(1, 3, LinkKind.MOTHER, 'Mother', ()), FamilyLink(2, 3, LinkKind.FATHER, 'Father', ()))
        observed = []
        for edges in (links, tuple(reversed(links))):
            root = ET.fromstring(
                render(FamilyGraph(people, edges, (), ()), {pid: f'/people/{pid}' for pid in (1, 2, 3)})
            )
            observed.append(
                {
                    element.attrib['id']: (
                        element.attrib['data-source'],
                        element.attrib['data-target'],
                        element.attrib['data-kind'],
                    )
                    for element in root.iter()
                    if 'data-source' in element.attrib
                }
            )
            self.assertEqual(
                {element.attrib['data-person-id'] for element in root.iter() if 'data-person-id' in element.attrib},
                {'1', '2', '3'},
            )
        self.assertEqual(observed[0], observed[1])
        self.assertEqual(len(observed[0]), 2)

    def test_real_graphs_keep_node_and_link_identity_and_compact_card_size(self) -> None:
        for wave, hhid, residents in ((2, 218183, False), (1, 101021, True), (4, 412804, True), (4, 401818, False)):
            with self.subTest(wave=wave, hhid=hhid, residents=residents):
                graph = self.kinship.household_family(wave, hhid, residents)
                svg = render(graph, {node.pid: f'/people/{node.pid}' for node in graph.nodes if node.indexed})
                layout = family_layout(svg)
                self.assertEqual({node.pid for node in layout.nodes}, {node.pid for node in graph.nodes})
                self.assertEqual(
                    {(edge.kind, edge.source, edge.target) for edge in layout.links},
                    {(edge.kind, edge.source, edge.target) for edge in graph.links},
                )
                self.assertTrue(all(node.width > 0 and node.height > 0 for node in layout.nodes))
                self.assertTrue(all(node.height <= 57.1 for node in layout.nodes))
                self.assertTrue(all(edge.path.startswith('M') for edge in layout.links))
                wire = json.dumps(asdict(layout), separators=(',', ':'))
                self.assertLess(len(wire), len(svg) / 3)
                self.assertNotIn('source_name', wire)
                self.assertNotIn('aria-description', wire)
                self.assertNotIn('/people/', wire)

    def test_household_layout_is_memoised_and_ignores_links_and_focus(self) -> None:
        for wave, hhid, residents in ((1, 101021, True), (4, 412804, False)):
            with self.subTest(wave=wave, hhid=hhid, residents=residents):
                graph, layout = self.kinship.household_layout(wave, hhid, residents)
                with mock.patch(
                    'explorer.persistence.graphviz.renderer.subprocess.run', side_effect=AssertionError('dot ran again')
                ):
                    again = self.kinship.household_layout(wave, hhid, residents)
                self.assertIs(again[0], graph)
                self.assertIs(again[1], layout)
                urls = {node.pid: f'/people/{node.pid}?from=1' for node in graph.nodes if node.indexed}
                self.assertEqual(layout, family_layout(render(graph, urls, focus=graph.nodes[0].pid)))


class RosterTests(SurveyTestCase):
    def test_roster_rows_in_pid_order(self) -> None:
        roster = DuckDbRoster(self.survey)
        rows = roster.roster(4, 401818)
        self.assertEqual(len(rows), 8)
        self.assertEqual([row.pid for row in rows], sorted(row.pid for row in rows))
        self.assertEqual(roster.roster(4, 1), ())

    def test_labels_and_indexed_people(self) -> None:
        roster = DuckDbRoster(self.survey)
        self.assertEqual(roster.labels(4, 'household_membership', 'r_mthpid')[44], 'Deceased')
        self.assertEqual(roster.labels(4, 'household_membership', 'no_such_field'), {})
        self.assertEqual(roster.indexed(frozenset({313753, 1})), frozenset({313753}))
        self.assertEqual(roster.indexed(frozenset()), frozenset())


class RelativesTests(SurveyTestCase):
    def waves(self, pid: int) -> dict[int, tuple[int | None, dict[Relative, Coresidence | str]]]:
        found = self.kinship.relatives(pid)
        return {
            wave.wave: (wave.hhid, {entry.relation: entry.status or entry.missing or '' for entry in wave.relatives})
            for wave in found.waves
        }

    def test_mother_in_another_household(self) -> None:
        reader = DuckDbRelatives(self.survey)
        wave = next(entry for entry in reader.relatives(301016) if entry[0] == 4)
        mother = next(link for link in wave[2] if link.relative is Relative.MOTHER)
        self.assertEqual((wave[1], mother.pid, mother.hhid), (411987, 301040, 411001))
        self.assertEqual(mother.source, 'individual_derived.best_mthpid')
        self.assertEqual(self.waves(301016)[4][1][Relative.MOTHER], Coresidence.IN_OTHER_HOUSEHOLD)

    def test_roster_code_for_a_deceased_father(self) -> None:
        reader = DuckDbRelatives(self.survey)
        wave = next(entry for entry in reader.relatives(301012) if entry[0] == 3)
        father = next(link for link in wave[2] if link.relative is Relative.FATHER)
        self.assertEqual((father.pid, father.roster_code, father.source), (None, 44, 'household_membership.r_fthpid'))
        self.assertEqual(self.waves(301012)[3][1][Relative.FATHER], Coresidence.DECEASED)

    def test_linked_mother_with_a_death_outcome(self) -> None:
        reader = DuckDbRelatives(self.survey)
        wave = next(entry for entry in reader.relatives(301211) if entry[0] == 4)
        mother = next(link for link in wave[2] if link.relative is Relative.MOTHER)
        self.assertEqual((mother.pid, mother.hhid, mother.deceased), (311712, None, True))

    def test_partner_from_the_resident_row_first(self) -> None:
        # Wave 4: non-resident row in household 412180 names 723529; the resident row in 413538 names 767238.
        reader = DuckDbRelatives(self.survey)
        wave = next(entry for entry in reader.relatives(303267) if entry[0] == 4)
        partner = next(link for link in wave[2] if link.relative is Relative.PARTNER)
        self.assertEqual((wave[1], partner.pid, partner.source), (413538, 767238, 'household_membership.r_parhpid'))

    def test_every_wave_with_a_record_is_listed(self) -> None:
        records = self.survey.execute('SELECT wave FROM person_wave WHERE pid = 301016 ORDER BY wave').fetchall()
        self.assertEqual(list(self.waves(301016)), [wave for (wave,) in records])
        self.assertEqual(DuckDbRelatives(self.survey).relatives(1), ())


class RoutesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.client = create_app(Path(cls.directory.name) / 'cohorts.sqlite').test_client()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def test_relatives_payload(self) -> None:
        response = self.client.get('/people/301016/relatives')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        payload = response.get_json()
        self.assertEqual(payload['pid'], 301016)
        wave = next(item for item in payload['waves'] if item['wave'] == 4)
        self.assertEqual(wave['hhid'], 411987)
        mother = next(item for item in wave['relatives'] if item['relation'] == 'mother')
        self.assertEqual(
            mother,
            {
                'relation': 'mother',
                'pid': 301040,
                'hhid': 411001,
                'status': 'in_other_household',
                'source': 'individual_derived.best_mthpid',
            },
        )
        for item in (entry for wave in payload['waves'] for entry in wave['relatives']):
            self.assertEqual('missing' in item, item['status'] is None)

    def test_missing_status_names_the_reason(self) -> None:
        payload = self.client.get('/people/301012/relatives').get_json()
        entries = [entry for wave in payload['waves'] for entry in wave['relatives']]
        self.assertTrue(
            all(entry['missing'] in ('no_record', 'missing_code') for entry in entries if 'missing' in entry)
        )

    def test_unknown_person_is_404(self) -> None:
        response = self.client.get('/people/1/relatives')
        self.assertEqual(response.status_code, 404)
        self.assertEqual(response.get_json()['error']['status'], 404)

    def test_diagram_routes_all_waves_empty_and_large_rosters(self) -> None:
        cases = [(1, 101028), (2, 210000), (3, 302787), (4, 401818), (4, 407986), (4, 412804), (4, 414063)]
        for wave, hhid in cases:
            for residents in ('1', '0'):
                with self.subTest(wave=wave, hhid=hhid, residents=residents):
                    response = self.client.get(f'/households/{wave}/{hhid}?residents={residents}', headers=JSON)
                    self.assertEqual(response.status_code, 200)
                    data = response.get_json()['data']
                    self.assertEqual(len(data['family']['nodes']), len(data['layout']['nodes']))
        self.assertTrue(self.client.get('/households/4/401818', headers=JSON).get_json()['data']['layout']['nodes'])
        empty = self.client.get('/households/4/414063?residents=1', headers=JSON).get_json()
        self.assertEqual(empty['data']['layout']['nodes'], [])


if __name__ == '__main__':
    unittest.main()
