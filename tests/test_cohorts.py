"""Fixed-panel membership, source classifications and cohort browser routes."""
import csv
import html
import io
import re
import unittest

from explorer.app import create_app
from explorer.cohorts import EmploymentState as State, cohort_history, employment_state
from explorer.data import Dataset, Filters, Gender, Employment

class CohortTests(unittest.TestCase):
    def test_wave_one_employed_counts_and_constant_denominator(self) -> None:
        with Dataset() as data:
            history = cohort_history(data,Filters(wave=1,employment=Employment.EMPLOYED))
            self.assertEqual(history.size,6003)
            expected = [(6003,0,0,0,0),(2509,440,1246,180,1628),(2747,543,1115,334,1264),(2752,365,1175,476,1235)]
            for snapshot,counts in zip(history.snapshots,expected,strict=True):
                self.assertEqual(tuple(snapshot.count(state) for state in (State.EMPLOYED,State.UNEMPLOYED,State.INACTIVE,State.DECEASED,State.NOT_RECORDED)),counts)
                self.assertEqual(sum(item.count for item in snapshot.states),6003)
                self.assertAlmostEqual(sum(item.percent for item in snapshot.states),100)
                self.assertEqual(snapshot.strict_unemployed+snapshot.discouraged,snapshot.count(State.UNEMPLOYED))
                self.assertEqual(sum(item.count for item in snapshot.missing_reasons),snapshot.count(State.NOT_RECORDED))
            self.assertEqual(history.snapshots[3].strict_unemployed,314)
            self.assertEqual(history.snapshots[3].discouraged,51)

    def test_baseline_filters_never_reselect_later_people(self) -> None:
        with Dataset() as data:
            baseline = Filters(wave=1,employment=Employment.EMPLOYED,gender=Gender.FEMALE,age_min=25,age_max=34,income_min=2000,income_max=10000)
            expected = {int(row[0]) for row in data.db.execute('''SELECT p.pid FROM person_wave p
                JOIN household_wave h USING(wave,hhid) WHERE p.wave=1 AND p.empl_stat=3 AND p.best_gen=2
                AND p.best_age_yrs BETWEEN 25 AND 34 AND h.hhincome>=2000 AND h.hhincome<10000''').fetchall()}
            self.assertTrue(expected)
            history = cohort_history(data,baseline)
            for wave in range(1,5):
                self.assertEqual({row.pid for row in history.people(wave)},expected)
                self.assertEqual(len(history.people(wave)),len(expected))
            self.assertTrue(any(row.age is not None and row.age>34 for row in history.people(4)))
            self.assertTrue(any(row.state!=State.EMPLOYED for row in history.people(4)))

    def test_missing_wave_slots_are_preserved(self) -> None:
        with Dataset() as data:
            history = cohort_history(data,Filters(wave=1))
            expected = {int(row[0]) for row in data.db.execute('''SELECT pid FROM person_wave WHERE wave=1
                EXCEPT SELECT pid FROM person_wave WHERE wave=4''').fetchall()}
            self.assertTrue(expected)
            absent = history.people(4,State.NO_EVIDENCE)
            self.assertEqual({row.pid for row in absent},expected)
            self.assertTrue(all(row.outcome=='No wave evidence' and row.employment_code is None for row in absent))
            self.assertEqual(len(history.observations),history.size*4)

    def test_later_baselines_include_same_people_and_missing_slots_in_all_waves(self) -> None:
        with Dataset() as data:
            for baseline_wave in (3,4):
                baseline=Filters(wave=baseline_wave,employment=Employment.EMPLOYED)
                expected={int(row[0]) for row in data.db.execute('SELECT pid FROM person_wave WHERE wave=? AND empl_stat=3',[baseline_wave]).fetchall()}
                history=cohort_history(data,baseline)
                self.assertEqual([snapshot.wave for snapshot in history.snapshots],[1,2,3,4])
                self.assertEqual(history.size,len(expected))
                for wave in range(1,5):
                    self.assertEqual({row.pid for row in history.people(wave)},expected)
                    self.assertEqual(sum(item.count for item in history.snapshots[wave-1].states),len(expected))
                observed={int(row[0]) for row in data.db.execute('SELECT pid FROM person_wave WHERE wave=1').fetchall()}
                self.assertEqual({row.pid for row in history.people(1,State.NO_EVIDENCE)},expected-observed)
                self.assertTrue(any(row.state!=State.EMPLOYED for row in history.people(1)))
                self.assertEqual(len(history.observations),len(expected)*4)

    def test_source_status_classification_does_not_infer_employment_or_death(self) -> None:
        self.assertEqual(employment_state(False,None,None),State.NO_EVIDENCE)
        self.assertEqual(employment_state(True,None,2),State.NOT_RECORDED)
        self.assertEqual(employment_state(True,-8,1),State.NOT_RECORDED)
        self.assertEqual(employment_state(True,0,1),State.INACTIVE)
        self.assertEqual(employment_state(True,1,1),State.UNEMPLOYED)
        self.assertEqual(employment_state(True,2,1),State.UNEMPLOYED)
        self.assertEqual(employment_state(True,3,1),State.EMPLOYED)
        for outcome in (6,8,9):
            self.assertEqual(employment_state(True,3,outcome),State.DECEASED)

    def test_history_export_has_every_pid_in_every_slot_even_when_view_filtered(self) -> None:
        client = create_app().test_client()
        response = client.get('/cohort.csv?wave=1&employment=3&follow_wave=4&state=unemployed')
        self.assertEqual(response.status_code,200)
        rows = list(csv.DictReader(io.StringIO(response.data.decode('utf-8-sig'))))
        self.assertEqual(len(rows),6003*4)
        with Dataset() as data:
            expected = {int(r[0]) for r in data.db.execute('SELECT pid FROM person_wave WHERE wave=1 AND empl_stat=3').fetchall()}
        for wave in range(1,5):
            records = [row for row in rows if int(row['wave'])==wave]
            self.assertEqual({int(row['pid']) for row in records},expected)
            self.assertTrue(all(row['baseline_wave']=='1' for row in records))
        self.assertEqual(sum(row['wave']=='4' and row['employment_state']=='Employed' for row in rows),2752)

    def test_routes_subgroups_empty_and_last_wave(self) -> None:
        client = create_app().test_client()
        for url in ['/cohort?wave=1&employment=3','/cohort?wave=1&employment=3&follow_wave=2&state=unemployed',
                    '/cohort?wave=4','/cohort?wave=3&follow_wave=2','/people/314585?cohort_wave=3&cohort_follow=1','/cohort?wave=1&size_min=1000','/cohort?wave=1&employment=3&follow_wave=1&state=unemployed']:
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code,200)
        for url in ['/cohort?wave=3&follow_wave=0','/cohort?wave=1&follow_wave=5','/cohort?state=invalid',
                    '/cohort?wave=0','/people/314585?cohort_wave=5','/people/314585?cohort_wave=2&cohort_follow=5']:
            self.assertEqual(client.get(url).status_code,400)

    def test_person_return_link_retains_baseline_and_followup_through_domain_change(self) -> None:
        client = create_app().test_client()
        for extra in ['', '&domain=education', '&module=adult&field=hours']:
            response = client.get('/people/314585?wave=2&employment=3&age_min=25&cohort_wave=1&cohort_follow=4&cohort_state=unemployed'+extra)
            self.assertEqual(response.status_code,200)
            match = re.search(r'href="([^"]+)">Return to cohort history',response.data.decode())
            self.assertIsNotNone(match)
            target = html.unescape(match.group(1))
            self.assertIn('wave=1',target)
            self.assertIn('follow_wave=4',target)
            self.assertIn('state=unemployed',target)
            self.assertIn('age_min=25',target)
            self.assertEqual(client.get(target).status_code,200)

if __name__=='__main__':
    unittest.main()
