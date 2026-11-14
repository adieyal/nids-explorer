"""KinshipFacade over fake ports (docs/design/phase6.md §7.1, §14): relatives, 404s and the layout caches."""

from __future__ import annotations

from collections.abc import Mapping
import unittest

from explorer.modules.kinship import (
    Coresidence,
    FamilyLayout,
    KinshipFacade,
    PersonNotFound,
    Relative,
    RelativeEntry,
    RelativeLink,
    RosterRow,
    WaveRelatives,
)

SVG = (
    '<svg xmlns="http://www.w3.org/2000/svg" width="20pt" height="10pt" viewBox="0 0 20 10"><g>'
    '<g id="family-person-5"><path d="M0,0 L4,0 L4,2 Z"/></g></g></svg>'
)


def row(pid: int, r_pres: int) -> RosterRow:
    return RosterRow(pid, r_pres, 1 if pid == 5 else 4, None, None, None, None, None, None, None, None, None, None)


class FakeRoster:
    def __init__(self, rows: tuple[RosterRow, ...], indexed: frozenset[int] = frozenset()) -> None:
        self.rows = rows
        self.indexed_pids = indexed
        self.asked: list[frozenset[int]] = []

    def roster(self, wave: int, hhid: int) -> tuple[RosterRow, ...]:
        return self.rows if hhid == 1 else ()

    def labels(self, wave: int, module: str, field: str) -> Mapping[int, str]:
        return {}

    def indexed(self, pids: frozenset[int]) -> frozenset[int]:
        self.asked.append(pids)
        return pids & self.indexed_pids


class FakeRelatives:
    def __init__(self, waves: tuple[tuple[int, int | None, tuple[RelativeLink, ...]], ...]) -> None:
        self.waves = waves

    def relatives(self, pid: int) -> tuple[tuple[int, int | None, tuple[RelativeLink, ...]], ...]:
        return self.waves if pid == 7 else ()


class FakeRenderer:
    def __init__(self) -> None:
        self.calls = 0

    def svg(self, dot: str) -> str:
        self.calls += 1
        return SVG


def facade(
    rows: tuple[RosterRow, ...] = (),
    waves: tuple[tuple[int, int | None, tuple[RelativeLink, ...]], ...] = (),
    indexed: frozenset[int] = frozenset(),
) -> tuple[KinshipFacade, FakeRenderer]:
    renderer = FakeRenderer()
    found = KinshipFacade.from_ports(
        roster=FakeRoster(rows, indexed), relatives=FakeRelatives(waves), renderer=renderer
    )
    return found, renderer


class RelativesTests(unittest.TestCase):
    def test_unknown_person_raises(self) -> None:
        kinship, _ = facade()
        with self.assertRaises(PersonNotFound):
            kinship.relatives(8)

    def test_entries_carry_status_or_the_missing_reason(self) -> None:
        mother = RelativeLink(Relative.MOTHER, 300, None, 20, False, 'individual_derived.best_mthpid')
        father = RelativeLink(Relative.FATHER, None, 44, None, False, 'household_membership.r_fthpid')
        partner = RelativeLink(Relative.PARTNER, None, -9, None, False, 'household_membership.r_parhpid')
        kinship, _ = facade(waves=((3, 10, (mother, father, partner)), (4, None, (mother,))), indexed=frozenset({300}))
        found = kinship.relatives(7)
        self.assertEqual(found.pid, 7)
        self.assertEqual(
            found.waves[0],
            WaveRelatives(
                3,
                10,
                (
                    RelativeEntry(Relative.MOTHER, 300, 20, Coresidence.IN_OTHER_HOUSEHOLD, None, mother.source),
                    RelativeEntry(Relative.FATHER, None, None, Coresidence.DECEASED, None, father.source),
                    RelativeEntry(Relative.PARTNER, None, None, None, 'missing_code', partner.source),
                ),
            ),
        )
        self.assertEqual(
            found.waves[1],
            WaveRelatives(4, None, (RelativeEntry(Relative.MOTHER, 300, 20, None, 'no_record', mother.source),)),
        )

    def test_relatives_without_a_person_page_are_not_linked(self) -> None:
        mother = RelativeLink(Relative.MOTHER, 300, None, 10, False, 'individual_derived.best_mthpid')
        kinship, _ = facade(waves=((1, 10, (mother,)),))
        (entry,) = kinship.relatives(7).waves[0].relatives
        self.assertIsNone(entry.pid)
        self.assertEqual((entry.hhid, entry.status, entry.source), (10, Coresidence.CO_RESIDENT, mother.source))

    def test_a_wave_without_relatives_is_kept(self) -> None:
        kinship, _ = facade(waves=((2, None, ()),))
        self.assertEqual(kinship.relatives(7).waves, (WaveRelatives(2, None, ()),))


class HouseholdLayoutTests(unittest.TestCase):
    def test_layout_is_memoised_per_household(self) -> None:
        kinship, renderer = facade(rows=(row(5, 1),))
        graph, layout = kinship.household_layout(1, 1, True)
        again = kinship.household_layout(1, 1, True)
        self.assertIs(again[0], graph)
        self.assertIs(again[1], layout)
        self.assertEqual(renderer.calls, 1)
        self.assertEqual([node.pid for node in layout.nodes], [5])

    def test_equal_graphs_share_one_graphviz_run(self) -> None:
        kinship, renderer = facade(rows=(row(5, 1),))
        residents = kinship.household_layout(1, 1, True)
        everyone = kinship.household_layout(1, 1, False)
        self.assertEqual(residents, everyone)
        self.assertEqual(renderer.calls, 1)

    def test_an_empty_graph_does_not_run_graphviz(self) -> None:
        kinship, renderer = facade(rows=(row(6, 2),))
        graph, layout = kinship.household_layout(1, 1, True)
        self.assertEqual(graph.nodes, ())
        self.assertEqual(layout, FamilyLayout(0, 0, '', (), ()))
        self.assertEqual(renderer.calls, 0)

    def test_household_family_reads_the_roster(self) -> None:
        kinship, renderer = facade(rows=(row(5, 1), row(6, 2)))
        self.assertEqual([node.pid for node in kinship.household_family(1, 1, False).nodes], [5, 6])
        self.assertEqual(kinship.household_family(1, 2, True).nodes, ())
        self.assertEqual(renderer.calls, 0)


if __name__ == '__main__':
    unittest.main()
