"""The search use case over fake ports (docs/design/phase7.md §1.2, §1.5)."""

import unittest

from explorer.modules.cohorts import CohortKind, CohortRef, CohortSummary, Status
from explorer.modules.concepts import Binding, Concept, Entity, FrozenMap, Kind, Source, SurveyModule
from explorer.modules.search import (
    CohortItem,
    ColumnEntry,
    ConceptItem,
    HouseholdEntry,
    HouseholdItem,
    PersonEntry,
    PersonItem,
    SearchFacade,
    SearchKind,
    VariableItem,
    ViewItem,
)
from explorer.modules.views import View, ViewPage

GEN = Source(
    SurveyModule.INDIVIDUAL_DERIVED, 'best_gen', 'g', frozenset({-9}), FrozenMap({1: 'male', 2: 'female'}), FrozenMap()
)


def concept(key: str, title: str, waves: tuple[int, ...]) -> Concept:
    return Concept(key, title, Entity.PERSON, Kind.CATEGORY, '', '', (), (Binding(waves, (GEN,), None, None),))


class FakeIds:
    def __init__(self) -> None:
        self.calls: list[tuple[str, str, int]] = []
        self.people_rows = [PersonEntry(401800 + n, 1 + n % 2, 2000, (1, 2, 3, 4)) for n in range(8)]
        self.people_rows.append(PersonEntry(401899, -9, None, (2,)))

    def people(self, prefix: str, limit: int) -> tuple[PersonEntry, ...]:
        self.calls.append(('people', prefix, limit))
        return tuple(row for row in self.people_rows if str(row.pid).startswith(prefix))[:limit]

    def households(self, prefix: str, limit: int) -> tuple[HouseholdEntry, ...]:
        self.calls.append(('households', prefix, limit))
        return tuple(HouseholdEntry(4, 401800 + n, n or None) for n in range(3) if str(401800 + n).startswith(prefix))[
            :limit
        ]

    def warm(self) -> None:
        self.calls.append(('warm', '', 0))


class FakeVariables:
    def __init__(self) -> None:
        self.reads = 0

    def columns(self) -> tuple[ColumnEntry, ...]:
        self.reads += 1
        return (
            ColumnEntry('individual_derived', 'bonu', 'Income from other bonuses from main job', (1, 2, 3, 4)),
            ColumnEntry('individual_derived', 'plot_flg', 'Income from subsistence agriculture on a plot', (2,)),
            ColumnEntry('household_derived', 'hhincome', 'Household monthly income', (1, 2, 3, 4)),
            ColumnEntry('adult', 'a_gen', 'Gender', (1, 2, 3, 4)),
        )


class FakeConcepts:
    def __init__(self) -> None:
        self.reads = 0
        self.concepts = {
            'gender': concept('gender', 'Gender', (1, 2, 3, 4)),
            'event_birth': concept('event_birth', 'Born since the previous wave', (2, 3, 4)),
            'event_death': concept('event_death', 'Died since the previous wave', (1, 2, 3, 4)),
            'household_income': concept('household_income', 'Monthly household income', (1, 2, 3, 4)),
        }

    def list_concepts(self) -> tuple[Concept, ...]:
        self.reads += 1
        return tuple(self.concepts.values())

    def bound_waves(self, key: str) -> tuple[int, ...]:
        return self.concepts[key].bindings[0].waves


class FakeCohorts:
    def __init__(self) -> None:
        self.reads = 0
        self.rows = [
            ('a', 'Low income households', CohortKind.DYNAMIC, 2),
            ('b', 'Income top decile, wave 1', CohortKind.SNAPSHOT, 1),
            ('c', 'Young women', CohortKind.DYNAMIC, 3),
        ]

    def list(self) -> tuple[CohortSummary, ...]:
        self.reads += 1
        return tuple(
            CohortSummary(CohortRef(id_, name, kind, 1), wave, '2026-11-13', Status.OK, None)
            for id_, name, kind, wave in self.rows
        )


class FakeViews:
    def __init__(self) -> None:
        self.reads = 0

    def list(self, page: ViewPage | None) -> tuple[View, ...]:
        self.reads += 1
        assert page is None
        return (View('v', 'Income by wave', ViewPage.OVERVIEW, (('wave', '2'),), (), '2026-11-13'),)


class SearchTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ids, self.variables, self.concepts = FakeIds(), FakeVariables(), FakeConcepts()
        self.cohorts, self.views = FakeCohorts(), FakeViews()
        self.search = SearchFacade.from_ports(
            ids=self.ids, variables=self.variables, concepts=self.concepts, cohorts=self.cohorts, views=self.views
        )

    def kinds(self, query: str, limit: int = 5) -> list[SearchKind]:
        return [group.kind for group in self.search.search(query, None, limit).groups]

    def test_a_digits_query_never_touches_text_sources(self) -> None:
        results = self.search.search('4018', None, 5)
        self.assertEqual([group.kind for group in results.groups], [SearchKind.PERSON, SearchKind.HOUSEHOLD])
        self.assertEqual((self.cohorts.reads, self.views.reads, self.variables.reads), (0, 0, 0))
        self.assertEqual(self.ids.calls, [('people', '4018', 6), ('households', '4018', 6)])

    def test_people_carry_the_gender_state_key_and_unmapped_codes_are_none(self) -> None:
        people = self.search.search('4018', frozenset({SearchKind.PERSON}), 50).groups[0].items
        self.assertEqual(people[0], PersonItem(401800, 'male', 2000, (1, 2, 3, 4)))
        self.assertEqual(people[1], PersonItem(401801, 'female', 2000, (1, 2, 3, 4)))
        self.assertEqual(people[-1], PersonItem(401899, None, None, (2,)))

    def test_fewer_than_two_digits_gives_no_id_results(self) -> None:
        self.assertEqual(self.search.search('4', None, 5).groups, ())
        self.assertEqual(self.ids.calls, [])

    def test_more_comes_from_asking_for_limit_plus_one(self) -> None:
        people, households = self.search.search('4018', None, 3).groups
        self.assertEqual((len(people.items), people.more), (3, True))
        self.assertEqual((len(households.items), households.more), (3, False))
        self.assertEqual(households.items[0], HouseholdItem(4, 401800, None))

    def test_an_empty_query_returns_recent_cohorts_and_views_only(self) -> None:
        cohorts, views = self.search.search('  ', None, 2).groups
        self.assertEqual([item.id for item in cohorts.items if isinstance(item, CohortItem)], ['a', 'b'])
        self.assertTrue(cohorts.more)
        self.assertEqual(views.items, (ViewItem('v', 'Income by wave', 'overview', (('wave', '2'),)),))
        self.assertEqual((self.variables.reads, self.concepts.reads, self.ids.calls), (0, 0, []))

    def test_one_character_matches_cohorts_and_views_only(self) -> None:
        self.assertEqual(self.kinds('g'), [SearchKind.COHORT])  # not the gender concept or column
        self.assertEqual(self.kinds('i'), [SearchKind.COHORT, SearchKind.VIEW])

    def test_text_groups_are_ranked_and_restricted_to_kinds(self) -> None:
        results = self.search.search(' inc ', None, 5)
        self.assertEqual(results.query, 'inc')
        groups = {group.kind: group for group in results.groups}
        self.assertEqual(list(groups), [SearchKind.COHORT, SearchKind.VIEW, SearchKind.CONCEPT, SearchKind.VARIABLE])
        self.assertEqual(
            [item.name for item in groups[SearchKind.COHORT].items if isinstance(item, CohortItem)],
            [
                'Income top decile, wave 1',
                'Low income households',
            ],
        )
        self.assertEqual(
            [item.key for item in groups[SearchKind.CONCEPT].items if isinstance(item, ConceptItem)],
            ['household_income', 'event_death', 'event_birth'],  # words; then substrings, four waves first
        )
        self.assertEqual(
            [item.column for item in groups[SearchKind.VARIABLE].items if isinstance(item, VariableItem)],
            ['bonu', 'plot_flg', 'hhincome'],
        )
        only = self.search.search('inc', frozenset({SearchKind.VARIABLE, SearchKind.PERSON}), 5)
        self.assertEqual([group.kind for group in only.groups], [SearchKind.VARIABLE])

    def test_groups_without_matches_are_left_out(self) -> None:
        self.assertEqual(self.kinds('zzz'), [])

    def test_columns_and_concepts_are_loaded_once_and_user_data_every_time(self) -> None:
        for _ in range(3):
            self.search.search('inc', None, 5)
        self.assertEqual((self.variables.reads, self.concepts.reads), (1, 1))
        self.assertEqual((self.cohorts.reads, self.views.reads), (3, 3))
        self.cohorts.rows.append(('d', 'Income earners', CohortKind.DYNAMIC, 4))
        names = [
            item.name for item in self.search.search('inc', None, 5).groups[0].items if isinstance(item, CohortItem)
        ]
        self.assertIn('Income earners', names)

    def test_warm_loads_the_fixed_sources_and_the_id_index(self) -> None:
        self.search.warm()
        self.assertEqual((self.variables.reads, self.concepts.reads), (1, 1))
        self.assertEqual(self.ids.calls, [('warm', '', 0)])


if __name__ == '__main__':
    unittest.main()
