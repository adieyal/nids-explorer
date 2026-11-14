"""Household continuity network (docs/design/phase6.md §6, §11.2): `continuing`, the network model, the facade's
component index, the DuckDB adapter against the real file, and the route."""

from collections import Counter
from collections.abc import Mapping
from pathlib import Path
import tempfile
from typing import ClassVar
import unittest

import duckdb
from flask import Flask

from explorer.app import create_app
from explorer.composition import build_households, connect
from explorer.modules.households import HouseholdNotFound, HouseholdsFacade, Link, continuing
from explorer.modules.households.domain.continuity import main_line
from explorer.modules.households.domain.network import (
    HouseholdNetwork,
    HouseholdNode,
    NetworkLink,
    build_network,
    components,
)
from explorer.persistence.duckdb.households.links import DuckDbHouseholdLinks

# The §3.1 definition in SQL for every pair of waves. P6-6 moves it to `persistence/duckdb/households/graph.py`
# as LINKS_SQL; this test then imports it from there.
LINKS_SQL = """
WITH residents AS (
    SELECT DISTINCT wave, hhid, pid FROM household_membership WHERE r_pres = 1 AND hhid > 0 AND pid > 0
), overlap AS (
    SELECT a.wave AS first_wave, a.hhid AS first_hhid, b.wave AS second_wave, b.hhid AS second_hhid,
           count(*) AS shared
    FROM residents a JOIN residents b ON a.pid = b.pid AND a.wave < b.wave
    GROUP BY ALL
), successor AS (
    SELECT first_wave, first_hhid, second_wave, arg_max(second_hhid, (shared, -second_hhid)) AS second_hhid
    FROM overlap GROUP BY ALL
), predecessor AS (
    SELECT second_wave, second_hhid, first_wave, arg_max(first_hhid, (shared, -first_hhid)) AS first_hhid
    FROM overlap GROUP BY ALL
)
SELECT o.first_wave, o.first_hhid, o.second_wave, o.second_hhid, o.shared,
       s.second_hhid IS NOT NULL AND p.first_hhid IS NOT NULL AS continues
FROM overlap o
LEFT JOIN successor s
    ON s.first_wave = o.first_wave AND s.first_hhid = o.first_hhid AND s.second_wave = o.second_wave
   AND s.second_hhid = o.second_hhid
LEFT JOIN predecessor p
    ON p.second_wave = o.second_wave AND p.second_hhid = o.second_hhid AND p.first_wave = o.first_wave
   AND p.first_hhid = o.first_hhid
"""


def pair(link: Link) -> tuple[int, int, int, int]:
    return (link.from_wave, link.from_hhid, link.to_wave, link.to_hhid)


class FakeLinks:
    def __init__(self, links: tuple[Link, ...], residents: Mapping[tuple[int, int], tuple[int, ...]]) -> None:
        self._links = links
        self._residents = residents
        self.all_links_calls = 0

    def links(self, wave: int, hhid: int) -> tuple[Link, ...]:
        return tuple(
            link
            for link in self._links
            if (wave, hhid) in ((link.from_wave, link.from_hhid), (link.to_wave, link.to_hhid))
        )

    def all_links(self) -> tuple[Link, ...]:
        self.all_links_calls += 1
        return self._links

    def residents(self, households: frozenset[tuple[int, int]]) -> Mapping[tuple[int, int], tuple[int, ...]]:
        return {household: self._residents[household] for household in households if household in self._residents}


class ContinuingTests(unittest.TestCase):
    def test_mutual_best_links_continue(self) -> None:
        links = (Link(1, 10, 2, 20, 3), Link(1, 10, 2, 21, 1), Link(1, 11, 2, 20, 1))
        self.assertEqual({(1, 10, 2, 20)}, continuing(links))

    def test_ties_go_to_the_lower_hhid(self) -> None:
        links = (Link(1, 10, 2, 21, 3), Link(1, 10, 2, 20, 3))
        self.assertEqual({(1, 10, 2, 20)}, continuing(links))
        both_ways = (Link(1, 11, 2, 20, 2), Link(1, 10, 2, 20, 2))
        self.assertEqual({(1, 10, 2, 20)}, continuing(both_ways))

    def test_a_best_match_that_is_not_mutual_does_not_continue(self) -> None:
        # 1:10's best successor is 2:20, but 2:20's best predecessor is 1:11.
        links = (Link(1, 10, 2, 20, 2), Link(1, 11, 2, 20, 3), Link(1, 10, 2, 21, 1))
        self.assertEqual({(1, 11, 2, 20)}, continuing(links))

    def test_each_pair_of_waves_is_separate(self) -> None:
        links = (Link(1, 10, 2, 20, 3), Link(1, 10, 3, 30, 2), Link(2, 20, 3, 31, 1), Link(2, 20, 3, 30, 4))
        self.assertEqual({(1, 10, 2, 20), (1, 10, 3, 30), (2, 20, 3, 30)}, continuing(links))

    def test_no_links_continue_nothing(self) -> None:
        self.assertEqual(frozenset(), continuing(()))


# 1:10 → 2:20 (3 shared) and 2:21 (1); 2:20 → 3:30; 3:30 → 4:40 and 4:41 (a split); 1:11 → 2:20 (a merge);
# 1:12, 4:50 and 3:60 are in no link.
LINKS = (
    Link(1, 10, 2, 20, 3),
    Link(1, 10, 2, 21, 1),
    Link(1, 11, 2, 20, 1),
    Link(2, 20, 3, 30, 4),
    Link(3, 30, 4, 40, 3),
    Link(3, 30, 4, 41, 1),
    Link(7, 7, 8, 8, 1),
)
RESIDENTS = {
    (1, 10): (1, 2, 3, 4),
    (1, 11): (9,),
    (1, 12): (50,),
    (2, 20): (1, 2, 3, 9),
    (2, 21): (4,),
    (3, 30): (1, 2, 3, 9),
    (3, 60): (),
    (4, 40): (1, 2, 3),
    (4, 41): (9,),
    (4, 50): (51,),
    (7, 7): (70,),
    (8, 8): (70,),
}


class ComponentsTests(unittest.TestCase):
    def test_households_are_grouped_by_adjacent_links(self) -> None:
        found = components(LINKS)
        connected = [(1, 10), (1, 11), (2, 20), (2, 21), (3, 30), (4, 40), (4, 41)]
        self.assertEqual(1, len({found[household] for household in connected}))
        self.assertEqual(1, len({found[(7, 7)], found[(8, 8)]}))
        self.assertNotEqual(found[(1, 10)], found[(7, 7)])
        self.assertNotIn((1, 12), found)

    def test_ids_count_up_in_household_order(self) -> None:
        self.assertEqual(
            {(1, 10): 0, (1, 11): 0, (2, 20): 0, (2, 21): 0, (3, 30): 0, (4, 40): 0, (4, 41): 0, (7, 7): 1, (8, 8): 1},
            dict(components(LINKS)),
        )


class BuildNetworkTests(unittest.TestCase):
    members = frozenset({(1, 10), (1, 11), (2, 20), (2, 21), (3, 30), (4, 40), (4, 41)})
    links = LINKS[:-1]

    def build(self, anchor: tuple[int, int]) -> HouseholdNetwork:
        return build_network(anchor, self.members, RESIDENTS, self.links)

    def test_nodes_are_ordered_by_wave_then_hhid(self) -> None:
        network = self.build((3, 30))
        self.assertEqual(
            [(1, 10), (1, 11), (2, 20), (2, 21), (3, 30), (4, 40), (4, 41)],
            [(node.wave, node.hhid) for node in network.nodes],
        )
        self.assertEqual(HouseholdNode(2, 20, (1, 2, 3, 9)), network.nodes[2])
        self.assertEqual(4, network.anchor)

    def test_links_are_ordered_and_carry_shared_pids_and_continuation(self) -> None:
        network = self.build((3, 30))
        self.assertEqual(
            (
                NetworkLink(0, 2, (1, 2, 3), True),
                NetworkLink(0, 3, (4,), False),
                NetworkLink(1, 2, (9,), False),
                NetworkLink(2, 4, (1, 2, 3, 9), True),
                NetworkLink(4, 5, (1, 2, 3), True),
                NetworkLink(4, 6, (9,), False),
            ),
            network.links,
        )

    def test_the_main_line_is_the_filmstrips_frames_as_node_indices(self) -> None:
        network = self.build((3, 30))
        self.assertEqual((0, 2, 4, 5), network.main_line)
        links = LINKS[:-1]
        frames = main_line(
            3,
            30,
            lambda wave, hhid: tuple(
                link
                for link in links
                if (wave, hhid) in ((link.from_wave, link.from_hhid), (link.to_wave, link.to_hhid))
            ),
        )
        self.assertEqual(
            [network.nodes[index].hhid for index in network.main_line if index is not None],
            [frame.hhid for frame in frames],
        )

    def test_every_anchor_of_a_component_gives_the_same_nodes_and_links(self) -> None:
        reference = self.build((3, 30))
        for anchor in self.members:
            found = self.build(anchor)
            self.assertEqual((reference.nodes, reference.links), (found.nodes, found.links))
            self.assertEqual(anchor, (found.nodes[found.anchor].wave, found.nodes[found.anchor].hhid))

    def test_a_main_line_that_stops_has_none_entries(self) -> None:
        network = self.build((2, 21))  # reached from 1:10; nothing follows it
        self.assertEqual((0, 3, None, None), network.main_line)

    def test_a_single_household_is_a_component_of_one(self) -> None:
        network = build_network((1, 12), frozenset({(1, 12)}), RESIDENTS, ())
        self.assertEqual(HouseholdNetwork(0, (HouseholdNode(1, 12, (50,)),), (), (0, None, None, None)), network)


class FacadeNetworkTests(unittest.TestCase):
    def test_the_component_index_is_built_once(self) -> None:
        ports = FakeLinks(LINKS, RESIDENTS)
        facade = HouseholdsFacade.from_ports(links=ports)
        facade.warm()
        first = facade.network(1, 10)
        second = facade.network(4, 41)
        facade.network(1, 12)
        self.assertEqual(1, ports.all_links_calls)
        self.assertEqual(7, len(first.nodes))
        self.assertEqual(first.nodes, second.nodes)

    def test_a_household_in_no_link_is_a_network_of_one(self) -> None:
        network = HouseholdsFacade.from_ports(links=FakeLinks(LINKS, RESIDENTS)).network(1, 12)
        self.assertEqual((HouseholdNode(1, 12, (50,)),), network.nodes)
        self.assertEqual((), network.links)

    def test_a_household_without_residents_is_a_network_of_one(self) -> None:
        network = HouseholdsFacade.from_ports(links=FakeLinks(LINKS, RESIDENTS)).network(3, 60)
        self.assertEqual((HouseholdNode(3, 60, ()),), network.nodes)

    def test_an_unknown_household_is_not_found(self) -> None:
        with self.assertRaises(HouseholdNotFound):
            HouseholdsFacade.from_ports(links=FakeLinks(LINKS, RESIDENTS)).network(1, 99)


class DuckDbNetworkTests(unittest.TestCase):
    connection: ClassVar[duckdb.DuckDBPyConnection]
    adapter: ClassVar[DuckDbHouseholdLinks]

    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.adapter = DuckDbHouseholdLinks(cls.connection)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()

    def test_all_links_are_every_adjacent_link(self) -> None:
        links = self.adapter.all_links()
        self.assertEqual(32_100, len(links))
        self.assertTrue(all(link.to_wave == link.from_wave + 1 for link in links))
        self.assertIn(Link(2, 212712, 3, 307312, 4), links)

    def test_residents_are_ascending_and_empty_for_a_household_without_any(self) -> None:
        empty = self.connection.execute(
            """SELECT wave, hhid FROM household_wave w WHERE NOT EXISTS (
                SELECT 1 FROM household_membership m
                WHERE m.wave = w.wave AND m.hhid = w.hhid AND m.r_pres = 1 AND m.pid > 0) LIMIT 1"""
        ).fetchone()
        assert empty is not None
        found = self.adapter.residents(frozenset({(3, 307312), (int(empty[0]), int(empty[1])), (1, 1)}))
        self.assertEqual(sorted(found[(3, 307312)]), list(found[(3, 307312)]))
        self.assertEqual({(3, 307312), (int(empty[0]), int(empty[1]))}, set(found))
        self.assertEqual((), found[(int(empty[0]), int(empty[1]))])

    def test_continues_in_sql_equals_continuing_over_every_pair_of_waves(self) -> None:
        rows = self.connection.execute(LINKS_SQL).fetchall()
        self.assertEqual(66_055, len(rows))
        links = [Link(int(a), int(b), int(c), int(d), int(shared)) for a, b, c, d, shared, _ in rows]
        in_sql = {(int(a), int(b), int(c), int(d)) for a, b, c, d, _, continues in rows if continues}
        self.assertEqual(in_sql, continuing(links))
        self.assertEqual(47_430, len(in_sql))

    def test_adjacent_continuations(self) -> None:
        links = self.adapter.all_links()
        self.assertEqual(25_018, len(continuing(links)))

    def test_components_and_the_largest_has_21_households(self) -> None:
        found = components(self.adapter.all_links())
        sizes = Counter(found.values())
        self.assertEqual(38_158 - 164, len(found))  # households in a link; 164 single households have none
        self.assertEqual(21, max(sizes.values()))

    def test_the_real_network_agrees_with_the_filmstrip(self) -> None:
        facade = build_households(self.connection)
        network = facade.network(3, 307312)
        anchor = network.nodes[network.anchor]
        self.assertEqual((3, 307312), (anchor.wave, anchor.hhid))
        frames = facade.filmstrip(3, 307312)
        self.assertEqual(
            [None if frame.hhid is None else (frame.wave, frame.hhid) for frame in frames],
            [
                None if index is None else (network.nodes[index].wave, network.nodes[index].hhid)
                for index in network.main_line
            ],
        )
        self.assertEqual(sorted(network.links, key=lambda link: (link.first, link.second)), list(network.links))


class NetworkRouteTests(unittest.TestCase):
    app: ClassVar[Flask]
    directory: ClassVar[tempfile.TemporaryDirectory[str]]

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.app = create_app(Path(cls.directory.name) / 'cohorts.sqlite', warm=True)
        cls.app.testing = True

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def test_the_payload_has_the_documented_shape(self) -> None:
        response = self.app.test_client().get('/households/3/307312/network')
        self.assertEqual(200, response.status_code)
        payload = response.get_json()
        self.assertEqual({'anchor', 'nodes', 'links', 'main_line'}, set(payload))
        self.assertEqual([3, 307312], payload['nodes'][payload['anchor']][:2])
        wave, hhid, residents = payload['nodes'][0]
        self.assertEqual(sorted(residents), residents)
        first, second, shared, continues = payload['links'][0]
        self.assertLess(first, second)
        self.assertIsInstance(continues, bool)
        self.assertEqual(sorted(shared), shared)
        self.assertEqual(4, len(payload['main_line']))
        self.assertEqual([wave, hhid], payload['nodes'][0][:2])

    def test_the_largest_component_has_21_households(self) -> None:
        with connect() as connection:
            found = components(DuckDbHouseholdLinks(connection).all_links())
        largest = Counter(found.values()).most_common(1)[0][0]
        wave, hhid = next(household for household, component in found.items() if component == largest)
        payload = self.app.test_client().get(f'/households/{wave}/{hhid}/network').get_json()
        self.assertEqual(21, len(payload['nodes']))

    def test_unknown_households_are_404(self) -> None:
        client = self.app.test_client()
        self.assertEqual(404, client.get('/households/3/1/network').status_code)
        self.assertEqual(404, client.get('/households/5/307312/network').status_code)


if __name__ == '__main__':
    unittest.main()
