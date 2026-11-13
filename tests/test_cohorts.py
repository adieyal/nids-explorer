"""Fixed-panel membership, source classifications and cohort browser routes."""
import csv
import io
from pathlib import Path
import tempfile
import unittest

from explorer.app import create_app
from explorer.cohorts import EmploymentState as State, cohort_history, employment_state, trajectories
from explorer.data import Dataset, Filters, Gender, Employment
from tests.legacy_selection import selected

class CohortTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.store = Path(directory.name) / 'cohorts.sqlite'

    def test_wave_one_employed_counts_and_constant_denominator(self) -> None:
        with selected(Filters(wave=1,employment=Employment.EMPLOYED)) as data:
            history = cohort_history(data,1)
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
        baseline = Filters(wave=1,employment=Employment.EMPLOYED,gender=Gender.FEMALE,age_min=25,age_max=34,income_min=2000,income_max=10000)
        with selected(baseline) as data:
            expected = {int(row[0]) for row in data.db.execute('''SELECT p.pid FROM person_wave p
                JOIN household_wave h USING(wave,hhid) WHERE p.wave=1 AND p.empl_stat=3 AND p.best_gen=2
                AND p.best_age_yrs BETWEEN 25 AND 34 AND h.hhincome>=2000 AND h.hhincome<10000''').fetchall()}
            self.assertTrue(expected)
            history = cohort_history(data,baseline.wave)
            for wave in range(1,5):
                self.assertEqual({row.pid for row in history.people(wave)},expected)
                self.assertEqual(len(history.people(wave)),len(expected))
            self.assertTrue(any(row.age is not None and row.age>34 for row in history.people(4)))
            self.assertTrue(any(row.state!=State.EMPLOYED for row in history.people(4)))

    def test_missing_wave_slots_are_preserved(self) -> None:
        with Dataset() as data:
            history = cohort_history(data,1)
            expected = {int(row[0]) for row in data.db.execute('''SELECT pid FROM person_wave WHERE wave=1
                EXCEPT SELECT pid FROM person_wave WHERE wave=4''').fetchall()}
            self.assertTrue(expected)
            absent = history.people(4,State.NO_EVIDENCE)
            self.assertEqual({row.pid for row in absent},expected)
            self.assertTrue(all(row.outcome=='No wave evidence' and row.employment_code is None for row in absent))
            self.assertEqual(len(history.observations),history.size*4)

    def test_later_baselines_include_same_people_and_missing_slots_in_all_waves(self) -> None:
        for baseline_wave in (3,4):
            with selected(Filters(wave=baseline_wave,employment=Employment.EMPLOYED)) as data:
                expected={int(row[0]) for row in data.db.execute('SELECT pid FROM person_wave WHERE wave=? AND empl_stat=3',[baseline_wave]).fetchall()}
                history=cohort_history(data,baseline_wave)
                self.assertEqual([snapshot.wave for snapshot in history.snapshots],[1,2,3,4])
                self.assertEqual(history.size,len(expected))
                for wave in range(1,5):
                    self.assertEqual({row.pid for row in history.people(wave)},expected)
                    self.assertEqual(sum(item.count for item in history.snapshots[wave-1].states),len(expected))
                observed={int(row[0]) for row in data.db.execute('SELECT pid FROM person_wave WHERE wave=1').fetchall()}
                self.assertEqual({row.pid for row in history.people(1,State.NO_EVIDENCE)},expected-observed)
                self.assertTrue(any(row.state!=State.EMPLOYED for row in history.people(1)))
                self.assertEqual(len(history.observations),len(expected)*4)

    def test_paths_and_links_are_actual_same_pid_transitions(self) -> None:
        with selected(Filters(wave=1,employment=Employment.EMPLOYED)) as data:
            history=cohort_history(data,1)
            paths=trajectories(history)
            expected=data.db.execute('''SELECT count(*) FROM person_wave a JOIN person_wave b USING(pid)
                JOIN person_wave c USING(pid) WHERE a.wave=1 AND a.empl_stat=3 AND b.wave=2
                AND b.empl_stat IN(1,2) AND c.wave=3 AND c.empl_stat=3''').fetchone()[0]
        self.assertEqual(len(paths.people),6003)
        self.assertTrue(all(len(person.states)==4 for person in paths.people))
        self.assertEqual(paths.states[0].value,'employed')
        self.assertEqual(sum(link.count for link in paths.transitions if link.from_wave==2),6003)
        self.assertEqual(next(link.count for link in paths.transitions if link.from_wave==2 and link.source.value=='unemployed' and link.target.value=='employed'),expected)
        self.assertEqual(expected,199)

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
        client = create_app(self.store).test_client()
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
        client = create_app(self.store).test_client()
        for url in ['/cohort?wave=1&employment=3','/cohort?wave=1&employment=3&follow_wave=2&state=unemployed',
                    '/cohort?wave=4','/cohort?wave=3&follow_wave=2','/people/314585?cohort_wave=3&cohort_follow=1','/cohort?wave=1&size_min=1000','/cohort?wave=1&employment=3&follow_wave=1&state=unemployed']:
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code,200)
        for url in ['/cohort?wave=3&follow_wave=0','/cohort?wave=1&follow_wave=5','/cohort?state=invalid',
                    '/cohort?wave=0','/people/314585?cohort_wave=5','/people/314585?cohort_wave=2&cohort_follow=5']:
            self.assertEqual(client.get(url).status_code,400)

if __name__=='__main__':
    unittest.main()
