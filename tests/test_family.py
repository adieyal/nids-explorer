"""Evidence-backed family structure and readable, navigable household diagrams."""
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

from explorer.app import create_app
from explorer.data import Dataset
from explorer.family import FamilyGraph, FamilyNode, FamilyLink, LinkKind, family_svg, household_family


class FamilyTests(unittest.TestCase):
    def test_identified_parents_marriage_and_grandchild(self) -> None:
        with Dataset() as data:
            graph=household_family(data,4,401818)
        links={(edge.source,edge.target,edge.kind):edge for edge in graph.links}
        self.assertEqual(len(graph.nodes),8)
        self.assertEqual(len(graph.links),12)
        self.assertIn((313753,313768,LinkKind.MARRIED),links)
        self.assertEqual(sum(edge.kind==LinkKind.MARRIED for edge in graph.links),1)
        self.assertIn((313769,630484,LinkKind.MOTHER),links)
        for child in (313769,313770,408748,408760,620376):
            self.assertIn((313753,child,LinkKind.FATHER),links)
            self.assertIn((313768,child,LinkKind.MOTHER),links)
            self.assertEqual({r.field for r in links[(313768,child,LinkKind.MOTHER)].evidence},
                {'individual_derived.best_mthpid','household_membership.r_mthpid'})
        self.assertTrue(all(edge.kind!=LinkKind.HEAD for edge in graph.links))

    def test_status_codes_do_not_create_relatives_and_head_roles_are_distinct(self) -> None:
        with Dataset() as data:
            graph=household_family(data,4,407986)
        self.assertEqual({node.pid for node in graph.nodes},{314585,756547,760135,762427})
        self.assertEqual(len(graph.links),3)
        self.assertTrue(all(edge.kind==LinkKind.HEAD and edge.source==314585 and edge.generations==2 for edge in graph.links))
        self.assertTrue(all(edge.label=='Grandchild of head' for edge in graph.links))
        self.assertTrue(any(r.raw=='44' and 'Deceased' in r.relationship.label for r in graph.readings))
        self.assertTrue(any(r.raw=='77' and r.relationship.pid is None for r in graph.readings))

    def test_head_ancestor_roles_point_from_older_generation_to_head(self) -> None:
        with Dataset() as data:
            for hhid,relative,head in ((102620,304862,711905),(101077,581023,581080)):
                graph=household_family(data,1,hhid)
                self.assertTrue(any(edge.kind==LinkKind.HEAD and edge.source==relative and edge.target==head and edge.generations==1 for edge in graph.links))

    def test_cohabitation_and_conflicting_marital_status_are_not_assumed_marriage(self) -> None:
        with Dataset() as data:
            cohab=household_family(data,1,101028)
            conflicting=household_family(data,1,101027)
        pair=next(edge for edge in cohab.links if {edge.source,edge.target}=={314552,314564})
        self.assertEqual(pair.kind,LinkKind.COHABITING)
        pair=next(edge for edge in conflicting.links if {edge.source,edge.target}=={314508,314540})
        self.assertEqual(pair.kind,LinkKind.PARTNER)
        self.assertTrue(any('differing marital statuses' in note for note in conflicting.notes))

    def test_nonresident_and_external_relatives_keep_boundary_labels(self) -> None:
        with Dataset() as data:
            residents=household_family(data,4,412804)
            everyone=household_family(data,4,412804,False)
            external=household_family(data,1,101021)
        father=next(node for node in residents.nodes if node.pid==769226)
        self.assertTrue(father.in_roster)
        self.assertFalse(father.in_selection)
        self.assertTrue(next(node for node in everyone.nodes if node.pid==769226).in_selection)
        mother=next(node for node in external.nodes if node.pid==720007)
        self.assertFalse(mother.in_roster)
        self.assertFalse(mother.in_selection)
        self.assertIn('Outside',mother.residency)
        self.assertIn((720007,406325),{(edge.source,edge.target) for edge in external.links})

    def test_conflicting_parent_claims_are_retained(self) -> None:
        with Dataset() as data:
            graph=household_family(data,1,101655)
        mothers={edge.source for edge in graph.links if edge.target==402334 and edge.kind==LinkKind.MOTHER}
        self.assertEqual(mothers,{710703,717780})
        self.assertTrue(any('402334' in note and 'different mother IDs' in note for note in graph.notes))

    def test_head_partner_claim_is_not_lost_when_people_connect_through_children(self) -> None:
        with Dataset() as data:
            graph=household_family(data,4,407733)
        self.assertTrue(any(edge.kind==LinkKind.HEAD and {edge.source,edge.target}=={308521,309044} for edge in graph.links))
        self.assertFalse(any(edge.kind==LinkKind.MARRIED and {edge.source,edge.target}=={308521,309044} for edge in graph.links))
        self.assertTrue(any('partner-ID fields point to other people' in note for note in graph.notes))

    def test_named_cohort_does_not_remove_other_household_members(self) -> None:
        with Dataset(scope_ids=(313753,),cohort_name='One member') as data:
            graph=household_family(data,4,401818)
        self.assertEqual(sum(node.in_selection for node in graph.nodes),8)
        self.assertEqual(len(graph.links),12)

    def test_svg_urls_and_source_text_are_escaped(self) -> None:
        node=FamilyNode(1,20,'Female','Resident','<script>alert("x")</script> & relative','Not recorded',True,True,True)
        graph=FamilyGraph((node,),(),(),())
        url='/people/1?wave=4&from_household=2&field=a%26b'
        svg=family_svg(graph,{1:url})
        root=ET.fromstring(svg)
        self.assertEqual(root.attrib['role'],'group')
        self.assertEqual(root.find('.//{http://www.w3.org/2000/svg}a').attrib['{http://www.w3.org/1999/xlink}href'],url)
        anchor=root.find('.//{http://www.w3.org/2000/svg}a')
        self.assertEqual(anchor.attrib['role'],'link')
        self.assertEqual(anchor.attrib['href'],url)
        self.assertEqual(anchor.attrib['aria-label'],'Open person 1 history')
        self.assertNotIn('<script>',svg)
        self.assertIn('&lt;script&gt;',svg)

    def test_svg_identity_and_relationship_metadata_survive_edge_reordering(self) -> None:
        people=tuple(FamilyNode(pid,20,'Not recorded','Resident','Family','Not recorded',True,True,True) for pid in (1,2,3))
        links=(FamilyLink(1,3,LinkKind.MOTHER,'Mother',()),FamilyLink(2,3,LinkKind.FATHER,'Father',()))
        observed=[]
        for edges in (links,tuple(reversed(links))):
            root=ET.fromstring(family_svg(FamilyGraph(people,edges,(),()),{pid:f'/people/{pid}' for pid in (1,2,3)}))
            observed.append({element.attrib['id']:(element.attrib['data-source'],element.attrib['data-target'],element.attrib['data-kind'])
                for element in root.iter() if 'data-source' in element.attrib})
            self.assertEqual({element.attrib['data-person-id'] for element in root.iter() if 'data-person-id' in element.attrib},{'1','2','3'})
        self.assertEqual(observed[0],observed[1])
        self.assertEqual(len(observed[0]),2)

    def test_diagram_routes_all_waves_empty_and_large_rosters(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            client=create_app(Path(directory)/'cohorts.sqlite').test_client()
            cases=[(1,101028),(2,210000),(3,302787),(4,401818),(4,407986),(4,412804),(4,414063)]
            for wave,hhid in cases:
                for residents in ('1','0'):
                    with self.subTest(wave=wave,hhid=hhid,residents=residents):
                        response=client.get(f'/households/{wave}/{hhid}?residents={residents}')
                        self.assertEqual(response.status_code,200)
                        data=response.get_json()['data']
                        self.assertEqual(len(data['family']['nodes']),len(data['layout']['nodes']))
            self.assertTrue(client.get('/households/4/401818').get_json()['data']['layout']['nodes'])
            self.assertEqual(client.get('/households/4/414063?residents=1').get_json()['data']['layout']['nodes'],[])


if __name__=='__main__':
    unittest.main()
