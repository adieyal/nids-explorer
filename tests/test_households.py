"""Household continuity (main line), its DuckDB links adapter, household domain cards and the household routes."""

import json
from pathlib import Path
import tempfile
from typing import ClassVar
import unittest

import duckdb
from flask import Flask

from explorer.app import create_app
from explorer.composition import build_concepts, build_distributions, build_domains, build_households, connect
from explorer.modules.concepts import ConceptsFacade, Entity
from explorer.modules.domains import DomainsFacade
from explorer.modules.households import Frame, HouseholdsFacade, Link
from explorer.modules.households.domain.continuity import main_line
from explorer.persistence.duckdb.households.links import DuckDbHouseholdLinks
from tests.user_concepts import temp_store_path

FIXTURES = Path(__file__).parent / 'fixtures' / 'trajectories'


class FakeLinks:
    def __init__(self, *links: Link) -> None:
        self._links = links
        self.calls: list[tuple[int, int]] = []

    def links(self, wave: int, hhid: int) -> tuple[Link, ...]:
        self.calls.append((wave, hhid))
        return tuple(
            link
            for link in self._links
            if (link.from_wave, link.from_hhid) == (wave, hhid) or (link.to_wave, link.to_hhid) == (wave, hhid)
        )


# 1:10 → 2:20 (3 shared) → 3:30 (2) → 4:40 (2), with rivals: 2:21 shares 3 with 1:10 too (tie, higher hhid),
# 3:31 shares 1 with 2:20, and 4:41 shares 2 with 3:30 (tie, higher hhid).
LINKS = (
    Link(1, 10, 2, 21, 3),
    Link(1, 10, 2, 20, 3),
    Link(2, 20, 3, 30, 2),
    Link(2, 20, 3, 31, 1),
    Link(3, 30, 4, 41, 2),
    Link(3, 30, 4, 40, 2),
    Link(1, 11, 2, 20, 1),
)


class MainLineTests(unittest.TestCase):
    def test_an_anchor_in_each_wave_walks_both_ways(self) -> None:
        line = (Frame(1, 10, 3), Frame(2, 20, 2), Frame(3, 30, 2), Frame(4, 40, 2))
        for anchor in line:
            assert anchor.hhid is not None
            found = main_line(anchor.wave, anchor.hhid, FakeLinks(*LINKS).links)
            self.assertEqual([frame.hhid for frame in line], [frame.hhid for frame in found], anchor)
            self.assertIsNone(found[anchor.wave - 1].shared)

    def test_shared_counts_point_towards_the_anchor(self) -> None:
        self.assertEqual(
            (Frame(1, 10, 3), Frame(2, 20, None), Frame(3, 30, 2), Frame(4, 40, 2)),
            main_line(2, 20, FakeLinks(*LINKS).links),
        )

    def test_ties_go_to_the_lower_hhid(self) -> None:
        self.assertEqual(20, main_line(1, 10, FakeLinks(*LINKS).links)[1].hhid)
        self.assertEqual(40, main_line(3, 30, FakeLinks(*LINKS).links)[3].hhid)

    def test_the_line_stops_at_a_gap(self) -> None:
        links = (Link(2, 20, 3, 30, 2), Link(1, 5, 3, 30, 4))  # a wave 1 → 3 link is not a step
        self.assertEqual(
            (Frame(1, None, None), Frame(2, 20, 2), Frame(3, 30, None), Frame(4, None, None)),
            main_line(3, 30, FakeLinks(*links).links),
        )

    def test_a_household_without_links_is_alone(self) -> None:
        self.assertEqual(
            (Frame(1, None, None), Frame(2, None, None), Frame(3, None, None), Frame(4, 7, None)),
            main_line(4, 7, FakeLinks().links),
        )

    def test_filmstrip_walks_from_the_anchor_in_both_directions(self) -> None:
        links = FakeLinks(*LINKS)
        frames = HouseholdsFacade.from_ports(links=links).filmstrip(3, 30)
        self.assertEqual([10, 20, 30, 40], [frame.hhid for frame in frames])
        self.assertEqual([(3, 30), (3, 30), (2, 20)], links.calls)  # forward from 3:30, then backward


class DuckDbHouseholdTests(unittest.TestCase):
    connection: ClassVar[duckdb.DuckDBPyConnection]
    concepts: ClassVar[ConceptsFacade]
    domains: ClassVar[DomainsFacade]
    directory: ClassVar[tempfile.TemporaryDirectory[str]]

    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection, temp_store_path())
        cls.directory = tempfile.TemporaryDirectory()
        distributions = build_distributions(cls.connection, cls.concepts)
        cls.domains = build_domains(cls.concepts, distributions, Path(cls.directory.name) / 'store.sqlite')

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()
        cls.directory.cleanup()

    def scalar(self, sql: str) -> int:
        row = self.connection.execute(sql).fetchone()
        assert row is not None
        return int(row[0])

    def test_links_touch_the_household_in_either_direction(self) -> None:
        self.assertEqual(
            (Link(2, 212712, 3, 307312, 4), Link(3, 307312, 4, 403826, 4)),
            DuckDbHouseholdLinks(self.connection).links(3, 307312),
        )

    def test_filmstrip_on_the_real_links(self) -> None:
        frames = build_households(self.connection).filmstrip(3, 307312)
        self.assertEqual((Frame(3, 307312, None), Frame(4, 403826, 4)), frames[2:])
        self.assertEqual(Frame(2, 212712, 4), frames[1])

    def test_household_cards_are_the_domain_cards_of_its_household_concepts(self) -> None:
        domain = next(
            entry
            for entry in self.domains.list_domains()
            if any(self.concepts.get_concept(key).entity is Entity.HOUSEHOLD for key in entry.concepts)
        )
        hhid = self.scalar('SELECT min(hhid) FROM household_wave WHERE wave = 1')
        pid = self.scalar(f'SELECT min(pid) FROM person_wave WHERE wave = 1 AND hhid = {hhid}')
        cards = self.domains.household_cards(domain.id, 1, hhid=hhid, persons=None, cohort_name=None)
        everything = [
            self.domains.card(key, 1, pid=pid, hhid=hhid, persons=None, cohort_name=None) for key in domain.concepts
        ]
        household = [card for card in everything if self.concepts.get_concept(card.concept).entity is Entity.HOUSEHOLD]
        self.assertTrue(household)
        self.assertEqual(household, list(cards))
        first = household[0]
        self.assertEqual(first, self.domains.card(first.concept, 1, pid=pid, hhid=hhid, persons=None, cohort_name=None))

    def test_a_domain_without_household_concepts_has_no_household_cards(self) -> None:
        entry = self.domains.create_domain('People only', ['employment_status', 'age'])
        self.assertEqual((), self.domains.household_cards(entry.id, 1, hhid=101011, persons=None, cohort_name=None))


class HouseholdRouteTests(unittest.TestCase):
    app: ClassVar[Flask]
    directory: ClassVar[tempfile.TemporaryDirectory[str]]

    @classmethod
    def setUpClass(cls) -> None:
        cls.directory = tempfile.TemporaryDirectory()
        cls.app = create_app(Path(cls.directory.name) / 'cohorts.sqlite')
        cls.app.testing = True

    @classmethod
    def tearDownClass(cls) -> None:
        cls.directory.cleanup()

    def test_cards_match_the_fixture_shape(self) -> None:
        response = self.app.test_client().get('/households/1/101012/cards?domain=finances')
        self.assertEqual(200, response.status_code)
        payload = response.get_json()
        fixture = json.loads((FIXTURES / 'household_cards.json').read_text(encoding='utf-8'))
        self.assertEqual(set(fixture), set(payload))
        self.assertEqual('finances', payload['domain'])
        self.assertTrue(payload['cards'])
        self.assertEqual(set(fixture['cards'][0]), set(payload['cards'][0]))
        self.assertIn('household_income', [card['indicator_id'] for card in payload['cards']])
        self.assertEqual({}, payload['indicators'])  # curated concepts are in the catalogue

    def test_cards_default_to_the_first_domain_with_a_household_concept(self) -> None:
        payload = self.app.test_client().get('/households/1/101012/cards').get_json()
        self.assertTrue(payload['cards'])

    def test_filmstrip_matches_the_fixture_shape(self) -> None:
        response = self.app.test_client().get('/households/3/307312/filmstrip?residents=1')
        self.assertEqual(200, response.status_code)
        payload = response.get_json()
        fixture = json.loads((FIXTURES / 'filmstrip.json').read_text(encoding='utf-8'))
        self.assertEqual(set(fixture), set(payload))
        self.assertEqual([1, 2, 3, 4], [frame['wave'] for frame in payload['frames']])
        self.assertEqual([212712, 307312, 403826], [frame['hhid'] for frame in payload['frames'][1:]])
        anchor = payload['frames'][2]
        self.assertEqual(set(fixture['frames'][0]), set(anchor))
        self.assertIsNone(anchor['shared'])
        self.assertEqual(4, payload['frames'][3]['shared'])
        self.assertEqual(set(fixture['family_tables']), set(payload['family_tables']))
        self.assertLess(anchor['layout'], len(payload['layouts']))
        if payload['frames'][0]['hhid'] is None:
            self.assertEqual({'wave': 1, 'hhid': None}, payload['frames'][0])

    def test_errors(self) -> None:
        client = self.app.test_client()
        self.assertEqual(404, client.get('/households/5/101011/filmstrip').status_code)
        self.assertEqual(404, client.get('/households/1/1/cards').status_code)
        self.assertEqual(400, client.get('/households/1/101012/filmstrip?residents=2').status_code)
        self.assertEqual(404, client.get('/households/1/101012/cards?domain=nope').status_code)


if __name__ == '__main__':
    unittest.main()
