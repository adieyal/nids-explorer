"""The compact wire geometry retains Graphviz positions without question metadata."""
from dataclasses import asdict
import json
import unittest
from unittest import mock

from explorer.data import Dataset
from explorer.family import family_svg, household_family
from explorer.layout import FamilyLayout, LayoutLink, LayoutNode, family_layout, household_layout
from explorer.family import LinkKind


class LayoutTests(unittest.TestCase):
    def test_extracts_round_card_bounds_and_relationship_curve(self) -> None:
        svg = '''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 150.5 90.25">
        <g transform="translate(10 80)">
          <g data-person-id="10"><path d="M12,-57C6,-57 0,-51 0,-45L0,-12C0,-6 6,0 12,0L92,0C98,0 104,-6 104,-12L104,-45C104,-51 98,-57 92,-57Z"/><text>Repeated metadata must not travel</text></g>
          <g data-source="10" data-target="11" data-kind="mother"><path d="M50,-10 C50,-8 60,-4 60,0"/><text x="70.5" y="-4.25">Mother</text></g>
        </g></svg>'''
        actual = family_layout(svg)
        self.assertEqual(actual, FamilyLayout(150.5,90.25,'translate(10 80)',
            (LayoutNode(10,0,-57,104,57),),
            (LayoutLink(LinkKind.MOTHER,10,11,'M50,-10 C50,-8 60,-4 60,0',70.5,-4.25),)))
        self.assertNotIn('Repeated metadata',json.dumps(asdict(actual)))
        self.assertNotIn('Mother',json.dumps(asdict(actual)))

    def test_empty_svg_has_no_geometry(self) -> None:
        self.assertEqual(family_layout(''),FamilyLayout(0,0,'',(),()))

    def test_real_graphs_keep_node_and_link_identity_and_compact_card_size(self) -> None:
        with Dataset() as data:
            for wave,hhid,residents in ((2,218183,False),(1,101021,True),(4,412804,True),(4,401818,False)):
                with self.subTest(wave=wave,hhid=hhid,residents=residents):
                    graph = household_family(data,wave,hhid,residents)
                    svg = family_svg(graph,{node.pid:f'/people/{node.pid}' for node in graph.nodes if node.indexed})
                    layout = family_layout(svg)
                    self.assertEqual({node.pid for node in layout.nodes},{node.pid for node in graph.nodes})
                    self.assertEqual({(edge.kind,edge.source,edge.target) for edge in layout.links},
                                     {(edge.kind,edge.source,edge.target) for edge in graph.links})
                    self.assertTrue(all(node.width>0 and node.height>0 for node in layout.nodes))
                    self.assertTrue(all(node.height<=57.1 for node in layout.nodes))
                    self.assertTrue(all(edge.path.startswith('M') for edge in layout.links))
                    wire = json.dumps(asdict(layout),separators=(',',':'))
                    self.assertLess(len(wire),len(svg)/3)
                    self.assertNotIn('source_name',wire)
                    self.assertNotIn('aria-description',wire)
                    self.assertNotIn('/people/',wire)

    def test_household_layout_is_memoised_and_ignores_links_and_focus(self) -> None:
        with Dataset() as data:
            for wave,hhid,residents in ((1,101021,True),(4,412804,False)):
                with self.subTest(wave=wave,hhid=hhid,residents=residents):
                    graph,layout = household_layout(data,wave,hhid,residents)
                    with mock.patch('explorer.family.subprocess.run',side_effect=AssertionError('dot ran again')):
                        again = household_layout(data,wave,hhid,residents)
                    self.assertIs(again[0],graph)
                    self.assertIs(again[1],layout)
                    urls = {node.pid:f'/people/{node.pid}?from=1' for node in graph.nodes if node.indexed}
                    focused = family_layout(family_svg(graph,urls,focus_pid=graph.nodes[0].pid))
                    self.assertEqual(layout,focused)


if __name__ == '__main__':
    unittest.main()
