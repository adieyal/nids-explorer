"""Integration checks against the real consolidated, read-only survey database."""
import csv
import io
import unittest

from explorer.app import create_app
from explorer.data import Dataset, Filters, Gender, Employment, Outcome, Module
from tests.legacy_selection import RULES, selected

class ExplorerTests(unittest.TestCase):
    def test_person_timeline_retains_identity_and_all_waves(self) -> None:
        with Dataset() as data:
            history = data.history(314585)
            self.assertEqual([o.wave for o in history],[1,2,3,4])
            self.assertEqual([o.person.age for o in history],[51,54,55,58])
            self.assertEqual([o.person.hhid for o in history],[101012,210000,310179,407986])
            self.assertIsNone(data.history(600000)[0].person)
            self.assertIn('Roster only',data.history(700015)[3].person.outcome)

    def test_multiple_roster_households_and_continuity_are_preserved(self) -> None:
        with Dataset() as data:
            self.assertEqual(len(data.memberships(316891,1)),2)
            edges = data.transitions(1,101028)
            self.assertEqual(len(edges),4)
            self.assertEqual(sorted(e.shared for e in edges),[1,1,4,10])
            self.assertTrue(all(e.shared==len(e.people) for e in edges))
            merged = [e for e in data.transitions(2,210001) if e.to_wave==2]
            self.assertEqual(len(merged),2)
            self.assertEqual(len(data.members(4,407986)),4)

    def test_positive_relationship_statuses_are_not_person_ids(self) -> None:
        with Dataset() as data:
            father = data.history(301013)[3].father
            self.assertIsNone(father.pid)
            self.assertEqual(father.label,'Deceased')
            partner = next(m.partner for m in data.members(1,103037) if m.pid==301012)
            self.assertIsNone(partner.pid)
            self.assertIn('deceased',partner.label.lower())
            real_relationship = data.relationship(4,'individual_derived','best_mthpid',314585)
            self.assertEqual(real_relationship.pid,314585)
            self.assertTrue(real_relationship.indexed)

    def test_source_numeric_values_and_known_missing_codes_are_readable(self) -> None:
        with Dataset() as data:
            _,fields = data.fields(4,314585,Module.INDIVIDUAL,'best_age_yrs')
            self.assertEqual(fields[0].value,'58')
            _,fields = data.fields(4,407986,Module.HOUSEHOLD,'hhincome')
            income = next(f for f in fields if f.variable.name=='hhincome')
            self.assertEqual(income.value,'1670')
            _,fields = data.fields(4,301013,Module.INDIVIDUAL,'best_fthpid')
            self.assertEqual(fields[0].value,'Deceased')
            self.assertEqual(fields[0].raw,'44')
            self.assertEqual(data.history(729458)[3].person.gender,'Unlabelled code -9')

    def test_range_drilldowns_only_narrow_and_match_displayed_counts(self) -> None:
        cases = [(Filters(age_min=20,age_max=40),'Age','total'),
                 (Filters(size_min=4,size_max=5),'Household resident count','households'),
                 (Filters(income_min=3000,income_max=7000),'Monthly household income','households')]
        for filters,title,metric in cases:
            with selected(filters) as data:
                original_ids = {p.pid for p in data.people(filters.wave,limit=None)}
                chart = next(c for c in data.summary(filters.wave,filters.predicate_filters()).charts if c.title==title)
            for bar in chart.bars:
                if not bar.count:
                    continue
                with self.subTest(title=title,bar=bar.label):
                    narrowed = RULES.matching_people(RULES.parse_filters(bar.filters),filters.wave)
                    with Dataset(selected=narrowed) as data:
                        self.assertEqual(getattr(data.summary(filters.wave,bar.filters),metric),bar.count)
                        self.assertTrue({p.pid for p in data.people(filters.wave,limit=None)} <= original_ids)

    def test_filter_list_and_export_match_independent_sql(self) -> None:
        filters = Filters(wave=4,gender=Gender.FEMALE,employment=Employment.EMPLOYED,
                          outcome=Outcome.SUCCESS,age_min=25,age_max=34,income_min=2000,income_max=10000)
        with selected(filters) as data:
            expected = {int(r[0]) for r in data.db.execute('''SELECT p.pid FROM person_wave p
                JOIN household_wave h USING(wave,hhid) WHERE p.wave=4 AND p.best_gen=2
                AND p.empl_stat=3 AND p.ind_outcome=1 AND p.best_age_yrs BETWEEN 25 AND 34
                AND h.hhincome>=2000 AND h.hhincome<10000''').fetchall()}
            self.assertGreater(len(expected),0)
            self.assertEqual(data.summary(4,filters.predicate_filters()).total,len(expected))
            self.assertEqual({p.pid for p in data.people(4,limit=None)},expected)
        response = create_app().test_client().get('/export.csv',query_string=filters.query(sort='age'))
        self.assertEqual(response.status_code,200)
        rows = list(csv.DictReader(io.StringIO(response.data.decode('utf-8-sig'))))
        self.assertEqual({int(row['pid']) for row in rows},expected)
        self.assertEqual(len(rows),len(expected))
        self.assertEqual([int(row['age_years']) for row in rows],sorted((int(row['age_years']) for row in rows),reverse=True))
        for row in rows:
            self.assertEqual(row['wave'],'4')
            self.assertEqual(row['gender'],'Female')
            self.assertEqual(row['employment'],'Employed')
            self.assertEqual(row['individual_outcome'],'Interview completed')
            self.assertTrue(2000<=float(row['nominal_monthly_household_income_full_imputations'])<10000)

    def test_charts_account_for_every_record_in_their_denominator(self) -> None:
        with Dataset() as data:
            for wave in range(1,5):
                summary = data.summary(wave,())
                for chart in summary.charts:
                    self.assertEqual(sum(bar.count for bar in chart.bars)+chart.missing,chart.denominator)

    def test_routes_errors_lookup_and_source_modules(self) -> None:
        client = create_app().test_client()
        for url in ['/','/people/314585','/households/1/101028','/households/4/407986?residents=0',
                    '/variables?q=income','/people/314585?wave=4&module=adult&field=income',
                    '/people/600000?wave=1','/?gender=unknown','/?sort=income']:
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code,200)
        for url in ['/?wave=5','/?age_min=-1','/?age_min=40&age_max=20','/?gender=invalid',
                    '/?sort=invalid','/people/314585?module=link','/households/4/407986?residents=2',
                    '/variables?module=invalid','/variables?catalog_wave=9','/lookup?identifier=bad']:
            with self.subTest(url=url):
                self.assertEqual(client.get(url).status_code,400)
        self.assertEqual(client.get('/people/999999999').status_code,404)
        self.assertEqual(client.get('/households/4/999999999').status_code,404)
        self.assertEqual(client.get('/households/5/407986').status_code,404)
        lookup = client.get('/lookup?kind=household&identifier=101028&wave=1&gender=2')
        self.assertEqual(lookup.status_code,200)
        self.assertIn('/households/1/101028',lookup.get_json()['redirect'])
        self.assertIn('gender=2',lookup.get_json()['redirect'])

    def test_return_from_nonresident_keeps_everyone_listed_view(self) -> None:
        client = create_app().test_client()
        url = '/people/316891?wave=1&from_household=106744&from_wave=1&from_residents=0'
        for target_url in [url,url+'&module=adult',url.replace('wave=1&from_household','wave=2&from_household')]:
            page = client.get(target_url)
            self.assertEqual(page.status_code,200)
            navigation = page.get_json()['data']['navigation_context']
            self.assertEqual((navigation['from_household'],navigation['from_wave'],navigation['from_residents']),('106744','1','0'))
            returned = client.get('/households/1/106744?residents=0').get_json()['data']
            self.assertEqual(returned['residency'],'0')
            self.assertIn(316891,[member['pid'] for member in returned['members']])

    def test_roster_source_fields_use_the_full_membership_key(self) -> None:
        with Dataset() as data:
            associations = data.memberships(316891,1)
            self.assertEqual(len(associations),2)
            for wave,hhid,residency,_ in associations:
                exists,fields = data.fields(wave,316891,Module.ROSTER,'r_pres',hhid)
                self.assertTrue(exists)
                self.assertEqual(fields[0].value,residency)
            with self.assertRaises(ValueError):
                data.fields(1,316891,Module.ROSTER)
            _,fields = data.fields(4,700015,Module.ROSTER,'r_gen',405745)
            self.assertEqual(fields[0].value,'Female')
        client = create_app().test_client()
        response = client.get('/people/700015?wave=4&module=household_membership&roster_hhid=405745&field=r_gen')
        self.assertEqual(response.status_code,200)
        data = response.get_json()['data']
        self.assertEqual((data['pid'],data['roster_hhid'],data['selected_module']),(700015,405745,'household_membership'))
        self.assertTrue(data['module_exists'])
        self.assertEqual([field['value'] for field in data['fields']],['2'])

    def test_variable_search_includes_category_labels(self) -> None:
        with Dataset() as data:
            total,variables = data.variables('Unemployed_Discouraged',4,Module.INDIVIDUAL)
            self.assertGreater(total,0)
            self.assertIn('empl_stat',{variable.name for variable in variables})

    def test_person_autocomplete_matches_index_and_keeps_global_lookup(self) -> None:
        client = create_app().test_client()
        response = client.get('/lookup/suggestions?q=314&kind=person&wave=4')
        self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        with Dataset() as data:
            expected = [r[0] for r in data.db.execute("SELECT pid FROM persons WHERE pid::VARCHAR LIKE '314%' ORDER BY pid LIMIT 8").fetchall()]
        self.assertEqual([match['identifier'] for match in response.json],expected)
        exact = client.get('/lookup/suggestions?q=314585&kind=person&wave=4&age_min=130').json
        self.assertEqual(exact[0]['identifier'],314585)
        self.assertIn('age 58',exact[0]['detail'])
        absent = client.get('/lookup/suggestions?q=600000&wave=1').json
        self.assertEqual(absent[0]['identifier'],600000)
        self.assertIn('no wave evidence',absent[0]['detail'])

    def test_household_autocomplete_is_wave_scoped(self) -> None:
        client = create_app().test_client()
        for wave,prefix in [(1,'101'),(4,'407')]:
            response = client.get('/lookup/suggestions',query_string={'q':prefix,'kind':'household','wave':wave})
            self.assertEqual(response.status_code,200)
            with Dataset() as data:
                expected = [r[0] for r in data.db.execute('SELECT hhid FROM household_wave WHERE wave=? AND starts_with(hhid::VARCHAR,?) ORDER BY hhid LIMIT 8',[wave,prefix]).fetchall()]
            self.assertEqual([match['identifier'] for match in response.json],expected)
            self.assertTrue(all(f'Wave {wave}' in match['detail'] for match in response.json))
        self.assertEqual(client.get('/lookup/suggestions?q=407986&kind=household&wave=1').json,[])
        self.assertIn('4 derived residents',client.get('/lookup/suggestions?q=407986&kind=household&wave=4').json[0]['detail'])

    def test_autocomplete_empty_short_invalid_and_unmatched_input(self) -> None:
        client = create_app().test_client()
        for query in ['q=','q=3','q=9999999999999999']:
            self.assertEqual(client.get('/lookup/suggestions?'+query).json,[])
        for query in ['q=31%25','q=abc','q=33333333333333333','q=314&kind=invalid','q=314&wave=9']:
            self.assertEqual(client.get('/lookup/suggestions?'+query).status_code,400)

if __name__=='__main__':
    unittest.main()
