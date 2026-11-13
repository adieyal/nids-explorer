"""Person-anchored household snapshots without invented household continuity."""
from pathlib import Path
import html
import re
from urllib.parse import parse_qs,urlsplit
import tempfile
import unittest

from explorer.app import create_app
from explorer.data import Dataset


class HouseholdHistoryTests(unittest.TestCase):
    def test_same_person_has_distinct_wave_households_and_real_roster_counts(self) -> None:
        with Dataset() as data:
            history=data.household_history(314585)
            self.assertEqual([item.wave for item in history],[1,2,3,4])
            self.assertEqual([item.households[0].hhid for item in history],[101012,210000,310179,407986])
            for item in history:
                association=item.households[0]
                self.assertTrue(association.link_file and association.in_roster and association.resident and association.available)
                expected=data.db.execute('SELECT count(*),count(*) FILTER(WHERE r_pres=1) FROM household_membership WHERE wave=? AND hhid=?',[item.wave,association.hhid]).fetchone()
                self.assertEqual((association.roster_count,association.resident_count),expected)

    def test_all_associations_remain_separate_with_nonresident_status(self) -> None:
        with Dataset() as data:
            history=data.household_history(316891)
        self.assertTrue(all(len(item.households)==2 for item in history))
        first,second=history[0].households
        self.assertEqual((first.hhid,second.hhid),(106506,106744))
        self.assertTrue(first.link_file and first.resident)
        self.assertFalse(second.link_file or second.resident)
        self.assertTrue(second.in_roster)

    def test_roster_only_and_missing_early_waves_do_not_carry_households(self) -> None:
        with Dataset() as data:
            roster_only=data.household_history(700015)
            later_child=data.household_history(600000)
            self.assertEqual(data.household_history(999999999),())
        for history in (roster_only,later_child):
            self.assertTrue(all(not item.households and not item.has_evidence for item in history[:3]))
        association=roster_only[3].households[0]
        self.assertEqual(association.hhid,405745)
        self.assertTrue(association.in_roster)
        self.assertFalse(association.resident or association.link_file)

    def test_saved_scope_does_not_hide_households_of_a_person(self) -> None:
        with Dataset(scope_ids=(314585,)) as data:
            history=data.household_history(316891)
        self.assertEqual(len(history),4)
        self.assertTrue(all(len(item.households)==2 for item in history))

    def test_person_return_context_survives_history_and_wave_changes(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            client=create_app(Path(root)/'cohorts.sqlite').test_client()
            context='wave=4&domain=education&cohort_wave=1&cohort_follow=4&cohort_state=unemployed&from_household=407986&from_wave=4&from_residents=0'
            person=client.get('/people/314585?'+context).data.decode()
            target=html.unescape(re.search(r'href="([^"]+)">Households across waves',person).group(1))
            history=client.get(target).data.decode()
            next_wave=html.unescape(re.search(r'<a class="household-wave-heading" href="([^"]+)"[^>]*>Wave 2</a>',history).group(1))
            history=client.get(next_wave).data.decode()
            back=html.unescape(re.search(r'href="([^"]+)">Back to person 314585',history).group(1))
            query=parse_qs(urlsplit(back).query)
            for key,value in {'domain':'education','cohort_wave':'1','cohort_follow':'4','cohort_state':'unemployed',
                              'from_household':'407986','from_wave':'4','from_residents':'0','wave':'2'}.items():
                self.assertEqual(query[key],[value])
            returned=client.get(back)
            self.assertEqual(returned.status_code,200)
            self.assertIn(b'Return to cohort history',returned.data)
            self.assertIn(b'Return to wave 4 household 407986',returned.data)
            for query in ('domain=invalid','cohort_wave=5','from_household=1&from_residents=2'):
                self.assertEqual(client.get('/people/314585/households?'+query).status_code,400)

    def test_story_frame_and_wave_controls_exist_for_record_gap_and_ambiguity(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            client=create_app(Path(root)/'cohorts.sqlite').test_client()
            for path in ('/people/314585/households?wave=4','/people/600000/households?wave=1','/people/316891/households?wave=1'):
                response=client.get(path)
                self.assertEqual(response.status_code,200)
                self.assertIn(b'data-household-story',response.data)
                self.assertIn(b'family-diagram',response.data)
                self.assertIn(b'Household snapshot wave',response.data)
                self.assertIn(b'household-changes',response.data)

    def test_routes_preserve_choices_and_validate_selected_household(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            client=create_app(Path(root)/'cohorts.sqlite').test_client()
            for wave,hhid in ((1,101012),(2,210000),(3,310179),(4,407986)):
                response=client.get(f'/people/314585/households?wave={wave}')
                self.assertEqual(response.status_code,200)
                self.assertIn(f'Household {hhid}'.encode(),response.data)
                self.assertIn(b'Family structure',response.data)
                self.assertIn(b'family-person-314585',response.data)
            ambiguous=client.get('/people/316891/households?wave=1')
            self.assertEqual(ambiguous.status_code,200)
            self.assertIn(b'More than one association',ambiguous.data)
            self.assertNotIn(b'<svg',ambiguous.data)
            self.assertEqual(client.get('/people/316891/households?wave=1&hhid=106744').status_code,200)
            roster=client.get('/people/700015/households?wave=4')
            self.assertIn(b'Non-resident',roster.data)
            self.assertIn(b'family-person-700015',roster.data)
            gap=client.get('/people/600000/households?wave=1')
            self.assertIn(b'No household recorded in wave 1',gap.data)
            self.assertNotIn(b'<svg',gap.data)
            for path in ('/people/314585/households?wave=0','/people/314585/households?wave=1&hhid=210000',
                         '/people/314585/households?hhid=0','/people/314585/households?residents=2'):
                self.assertEqual(client.get(path).status_code,400)
            self.assertEqual(client.get('/people/999999999/households').status_code,404)


if __name__=='__main__':
    unittest.main()
