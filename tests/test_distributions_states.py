"""`state_counts` with fake ports: intersection with the scope, the per-wave cache and the refusals
(docs/design/phase6.md §9.3, §11.3)."""

from collections.abc import Mapping
import unittest

from explorer.modules.concepts import Concept, ConceptNotFound, Entity, Kind, State
from explorer.modules.concepts import ValuePlan as Plan
from explorer.modules.distributions import (
    DistributionsFacade,
    InvalidStateRequest,
    StatePeople,
    WaveStateCount,
)

YES_NO = (State('yes', 'Yes'), State('no', 'No'))


def concept(key: str, kind: Kind = Kind.CATEGORY, entity: Entity = Entity.PERSON) -> Concept:
    return Concept(key, key, entity, kind, '', '', YES_NO if kind is Kind.CATEGORY else (), ())


WAVES = {'event_marriage': (2, 3, 4), 'event_death': (1, 2, 3, 4)}


class FakePlans:
    def __init__(self) -> None:
        self.revisions = 0
        self._concepts = {
            item.key: item
            for item in (
                concept('event_marriage'),
                concept('event_death'),
                concept('hours', Kind.NUMBER),
                concept('household_status', entity=Entity.HOUSEHOLD),
            )
        }

    def get_concept(self, key: str) -> Concept:
        try:
            return self._concepts[key]
        except KeyError:
            raise ConceptNotFound(key) from None

    def bound_waves(self, key: str) -> tuple[int, ...]:
        return WAVES[key]

    def plan(self, key: str, wave: int) -> Plan:
        return Plan(key, wave, Entity.PERSON, Kind.CATEGORY, (), None, None, derivation=None, relation=None)

    def revision(self) -> int:
        return self.revisions


class FakeCounts:
    """Everyone holds a state in (concept, wave): people 1..9 are in `yes` for wave w when divisible by w, the rest in
    `no`; people above 9 hold none."""

    def __init__(self) -> None:
        self.reads: list[tuple[str, int]] = []

    def state_people(self, plan: Plan) -> StatePeople:
        self.reads.append((plan.concept, plan.wave))
        yes = frozenset(person for person in range(1, 10) if person % plan.wave == 0)
        return StatePeople({'yes': yes, 'no': frozenset(range(1, 10)) - yes}, frozenset(range(1, 10)))

    def counts(self, *args: object) -> object:
        raise NotImplementedError

    def outcomes(self, *args: object) -> Mapping[object, int]:
        raise NotImplementedError

    def tally(self, *args: object) -> object:
        raise NotImplementedError


class StateCountsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plans = FakePlans()
        self.counts = FakeCounts()
        self.facade = DistributionsFacade.from_ports(counts=self.counts, concepts=self.plans)  # type: ignore[arg-type]

    def test_counts_each_collected_wave_ascending_for_everyone(self) -> None:
        result = self.facade.state_counts(('event_marriage', 'event_death'), 'yes', None)
        self.assertEqual(result.state, 'yes')
        self.assertEqual([row.concept for row in result.rows], ['event_marriage', 'event_death'])
        self.assertEqual(
            result.rows[0].waves,
            (WaveStateCount(2, 4, 9), WaveStateCount(3, 3, 9), WaveStateCount(4, 2, 9)),
        )
        self.assertEqual([entry.wave for entry in result.rows[1].waves], [1, 2, 3, 4])
        self.assertEqual(result.rows[1].waves[0], WaveStateCount(1, 9, 9))

    def test_intersects_both_counts_with_the_scope(self) -> None:
        scope = frozenset({2, 3, 4, 100})
        (row,) = self.facade.state_counts(('event_marriage',), 'yes', scope).rows
        self.assertEqual(row.waves, (WaveStateCount(2, 2, 3), WaveStateCount(3, 1, 3), WaveStateCount(4, 1, 3)))
        (row,) = self.facade.state_counts(('event_marriage',), 'no', scope).rows
        self.assertEqual(row.waves[0], WaveStateCount(2, 1, 3))

    def test_an_empty_scope_counts_nothing(self) -> None:
        (row,) = self.facade.state_counts(('event_marriage',), 'yes', frozenset()).rows
        self.assertEqual([(entry.count, entry.observed) for entry in row.waves], [(0, 0)] * 3)

    def test_reads_each_concept_and_wave_once_whatever_the_state_or_scope(self) -> None:
        self.facade.state_counts(('event_marriage',), 'yes', None)
        self.facade.state_counts(('event_marriage',), 'no', frozenset({1, 2}))
        self.facade.state_counts(('event_marriage', 'event_death'), 'yes', frozenset({3}))
        self.assertEqual(sorted(self.counts.reads), sorted({(k, w) for k, ws in WAVES.items() for w in ws}))

    def test_a_new_concepts_revision_reads_again(self) -> None:
        self.facade.state_counts(('event_marriage',), 'yes', None)
        self.plans.revisions += 1
        self.facade.state_counts(('event_marriage',), 'yes', None)
        self.assertEqual(self.counts.reads, [('event_marriage', w) for w in (2, 3, 4)] * 2)

    def test_the_cache_holds_64_concept_waves(self) -> None:
        self.facade.state_counts(('event_marriage',), 'yes', None)
        for revision in range(1, 23):  # 22 revisions of 3 waves push the first 3 of 69 entries out of 64
            self.plans.revisions = revision
            self.facade.state_counts(('event_marriage',), 'yes', None)
        self.plans.revisions = 0
        self.counts.reads.clear()
        self.facade.state_counts(('event_marriage',), 'yes', None)
        self.assertEqual(len(self.counts.reads), 3)

    def test_refuses_what_cannot_be_counted_naming_the_concept_and_reading_nothing(self) -> None:
        cases = {
            "No concept is called 'nothing'": (('event_marriage', 'nothing'), 'yes'),
            'hours is not a person category concept': (('hours',), 'yes'),
            'household_status is not a person category concept': (('household_status',), 'yes'),
            "event_marriage has no state 'maybe'": (('event_marriage', 'event_death'), 'maybe'),
            "event_marriage has no state ''": (('event_marriage',), ''),
            'Choose from 1 to 16 concepts': ((), 'yes'),
            'Choose from 1 to 16 concepts.': (('event_marriage',) * 17, 'yes'),
        }
        for message, (keys, state) in cases.items():
            with self.subTest(message), self.assertRaisesRegex(InvalidStateRequest, message):
                self.facade.state_counts(keys, state, None)
        self.assertEqual(self.counts.reads, [])

    def test_sixteen_concepts_are_allowed(self) -> None:
        result = self.facade.state_counts(('event_death',) * 16, 'yes', None)
        self.assertEqual(len(result.rows), 16)


if __name__ == '__main__':
    unittest.main()
