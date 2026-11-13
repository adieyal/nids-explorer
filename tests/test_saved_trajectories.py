import csv
import io
import tempfile
from collections import Counter
from pathlib import Path
import unittest

from explorer.app import create_app
from explorer.cohorts import cohort_history,trajectories
from explorer.data import Filters,Employment
from tests.legacy_selection import selected
from explorer.saved import CohortStore

class SavedTrajectoryTests(unittest.TestCase):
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

    def test_store_snapshot_persists_and_never_overwrites_duplicate_name(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'cohorts.sqlite'
            store=CohortStore(path)
            saved=store.save('Under 25',1,('age:..24',),(314585,760135,314585))
            loaded=CohortStore(path).get(saved.summary.identifier)
            self.assertEqual(loaded.members,(314585,760135))
            self.assertEqual(loaded.summary.count,2)
            with self.assertRaises(ValueError):store.save('under 25',4,(),(1,))
            self.assertEqual(store.get(saved.summary.identifier).members,(314585,760135))

    def test_named_scope_applies_to_overview_export_and_domain_peers(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'cohorts.sqlite'
            saved=CohortStore(path).save('Known family',4,(),(314585,760135))
            client=create_app(path).test_client()
            response=client.get('/cohort?cohort_id='+saved.summary.identifier)
            self.assertEqual(response.status_code,200)
            self.assertEqual(response.get_json()['active_cohort_id'],saved.summary.identifier)
            self.assertEqual(client.get('/session?cohort_id='+saved.summary.identifier).get_json()['active_cohort']['name'],'Known family')
            history=client.get('/cohort.csv?wave=1')
            slots=list(csv.DictReader(io.StringIO(history.data.decode('utf-8-sig'))))
            self.assertEqual(len(slots),8)
            self.assertEqual({slot['wave'] for slot in slots},{'1','2','3','4'})
            self.assertEqual({slot['baseline_wave'] for slot in slots},{'4'})
            self.assertEqual({int(slot['pid']) for slot in slots},{314585,760135})
            response=client.get('/export.csv?wave=4')
            rows=list(csv.DictReader(io.StringIO(response.data.decode('utf-8-sig'))))
            self.assertEqual({int(row['pid']) for row in rows},{314585,760135})
            person=client.get('/people/314585?wave=4&domain=finances&cohort_id='+saved.summary.identifier,headers={'Accept':'application/json'})
            card=person.get_json()['data']['indicator_cards'][0]
            self.assertEqual(card['numeric']['count'],1)
            self.assertEqual(card['numeric']['percentile'],50)
            self.assertIn('Known family',card['population'])
            cleared=client.post('/saved-cohorts/activate',data={'cohort_id':'','return_to':'/'})
            self.assertEqual(cleared.status_code,200)
            self.assertEqual(cleared.get_json(),{'redirect':'/'})
            self.assertEqual(client.get('/health').status_code,200)

    def test_save_selection_and_snapshot_followups_ignore_changed_filters(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'cohorts.sqlite'
            client=create_app(path).test_client()
            response=client.post('/saved-cohorts',data={'name':'Unemployed under-25s','wave':'1','employment':'unemployed','age_max':'24'})
            self.assertEqual(response.status_code,200)
            saved=CohortStore(path).summaries()[0]
            self.assertEqual(response.get_json(),{'redirect':'/cohort?cohort_id='+saved.identifier})
            saved=CohortStore(path).summaries()[0]
            self.assertTrue(saved.count>0)
            export=client.get('/cohort.csv?wave=4&employment=3&age_min=100')
            rows=list(csv.DictReader(io.StringIO(export.data.decode('utf-8-sig'))))
            self.assertEqual(len(rows),saved.count*4)
            self.assertEqual({row['baseline_wave'] for row in rows},{'1'})
            self.assertEqual(set(Counter(row['pid'] for row in rows).values()),{4})
            self.assertEqual(client.post('/saved-cohorts',data={'name':'Unemployed under-25s','wave':'1'}).status_code,400)
            self.assertEqual(client.post('/saved-cohorts/activate',data={'return_to':'//example.com'}).status_code,400)
            self.assertEqual(client.get('/cohort?cohort_id=unknown').status_code,404)

    def test_text_suggestions_have_real_field_and_variable_matches(self) -> None:
        client=create_app().test_client()
        for scope in ('variables','fields'):
            response=client.get('/search/suggestions',query_string={'q':'hhincome','scope':scope,'module':'household_derived','wave':'4','catalog_wave':'4'})
            self.assertEqual(response.status_code,200)
            self.assertTrue(any('hhincome' in identifier for identifier in response.get_json()['variables']))
            self.assertLessEqual(len(response.get_json()['variables']),8)
        self.assertEqual(client.get('/search/suggestions?q=x').get_json()['variables'],[])
        self.assertEqual(client.get('/search/suggestions?module=invalid').status_code,400)

if __name__=='__main__':unittest.main()
