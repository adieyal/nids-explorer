"""Validate curated profile semantics and ranks against independent survey queries."""
import unittest

from explorer.app import create_app
from explorer.data import Dataset
from explorer.domains import DOMAINS, Domain, domain_cards, numeric_context

class DomainTests(unittest.TestCase):
    def test_midrank_ties_empty_and_single_value(self) -> None:
        result = numeric_context([30,20,10,20],20)
        self.assertEqual((result.below,result.equal,result.above),(1,2,1))
        self.assertEqual(result.percentile,50)
        self.assertEqual(result.median,20)
        self.assertIsNone(numeric_context([],20).percentile)
        self.assertEqual(numeric_context([7],7).percentile,50)
        self.assertIsNone(numeric_context([1,2,3],None).percentile)

    def test_income_percentile_matches_sql_and_households_are_not_duplicated(self) -> None:
        with Dataset() as data:
            card = domain_cards(data,314585,4,407986,Domain.FINANCES)[0]
            n,below,equal,med = data.db.execute('''SELECT count(*),count(*) FILTER(WHERE hhincome<1670),
                count(*) FILTER(WHERE hhincome=1670),median(hhincome)
                FROM household_derived WHERE wave=4 AND hhincome>=0''').fetchone()
            self.assertEqual(card.numeric.count,n)
            self.assertEqual(card.total,11895)
            self.assertEqual(card.numeric.median,med)
            self.assertAlmostEqual(card.numeric.percentile,100*(below+equal/2)/n)
            self.assertEqual(card.value,'R1,670.00')

    def test_categories_have_frequency_not_percentiles_and_all_responses_accounted(self) -> None:
        with Dataset() as data:
            card = domain_cards(data,314585,4,407986,Domain.EDUCATION)[0]
            total,same = data.db.execute('''SELECT count(*),count(*) FILTER(WHERE best_edu=25)
                FROM individual_derived WHERE wave=4 AND best_edu>=0''').fetchone()
            self.assertEqual(card.total-card.excluded,total)
            self.assertAlmostEqual(card.same_percent,100*same/total)
            self.assertIsNone(card.numeric)
            self.assertEqual(sum(bar.count for bar in card.categories),total)
            self.assertAlmostEqual(sum(bar.percent for bar in card.categories),100)
            self.assertEqual(sum(bar.current for bar in card.categories),1)

    def test_missing_pay_and_uncollected_wealth_do_not_become_zero_or_ranks(self) -> None:
        with Dataset() as data:
            pay = domain_cards(data,314585,4,407986,Domain.WORK)[2]
            self.assertFalse(pay.available)
            self.assertIsNone(pay.numeric.percentile)
            wealth = domain_cards(data,314585,1,101012,Domain.FINANCES)[2]
            self.assertFalse(wealth.available)
            self.assertIsNone(wealth.numeric)
            self.assertIn('Not collected',wealth.value)

    def test_negative_net_worth_is_retained(self) -> None:
        with Dataset() as data:
            pid,value = data.db.execute('''SELECT pid,pi_net_worth_i FROM individual_derived
                WHERE wave=4 AND pi_net_worth_i<0 AND pi_net_worth_i NOT IN (-9,-8,-5,-3) ORDER BY pid LIMIT 1''').fetchone()
            card = domain_cards(data,pid,4,None,Domain.FINANCES)[2]
            self.assertTrue(card.available)
            self.assertTrue(card.value.startswith('−R'))
            self.assertIsNotNone(card.numeric.percentile)
            expected = data.db.execute('''SELECT count(*) FROM individual_derived WHERE wave=4
                AND pi_net_worth_i IS NOT NULL AND pi_net_worth_i NOT IN (-9,-8,-5,-3)''').fetchone()[0]
            self.assertEqual(card.numeric.count,expected)

    def test_child_health_uses_child_comparison_group(self) -> None:
        with Dataset() as data:
            card = domain_cards(data,760135,4,407986,Domain.HEALTH)[0]
            self.assertEqual(card.variable.module,'child')
            self.assertIn('child questionnaire',card.population)
            expected = data.db.execute('SELECT count(*) FROM child WHERE wave=4 AND c_hldes IN (1,2,3,4,5)').fetchone()[0]
            self.assertEqual(card.total-card.excluded,expected)

    def test_six_domains_render_across_all_releases(self) -> None:
        client = create_app().test_client()
        self.assertEqual(len(DOMAINS),6)
        for wave in range(1,5):
            for domain in Domain:
                with self.subTest(wave=wave,domain=domain):
                    response = client.get(f'/people/314585?wave={wave}&domain={domain}')
                    self.assertEqual(response.status_code,200)
                    data = response.get_json()['data']
                    self.assertEqual(data['selected_domain'],domain.value)
                    self.assertEqual(data['navigation_context']['domain'],domain.value)
                    self.assertEqual(len(data['indicator_cards']),len(DOMAINS[domain].indicators))
        self.assertEqual(client.get('/people/314585?domain=invalid').status_code,400)

    def test_benchmarks_ignore_overview_filters_and_raw_fields_remain_available(self) -> None:
        client = create_app().test_client()
        plain = client.get('/people/314585?domain=finances').get_json()['data']
        filtered = client.get('/people/314585?domain=finances&age_min=130&gender=1').get_json()['data']
        self.assertAlmostEqual(plain['indicator_cards'][0]['numeric']['percentile'],15.0,places=0)
        self.assertEqual(filtered['indicator_cards'][0]['numeric'],plain['indicator_cards'][0]['numeric'])
        raw = client.get('/people/314585?domain=work&module=adult&field=em1hrs').get_json()['data']
        self.assertEqual((raw['selected_domain'],raw['selected_module'],raw['field_search']),('work','adult','em1hrs'))
        self.assertEqual([field['variable_id'] for field in raw['fields']],['4:adult:w4_a_em1hrs'])

if __name__=='__main__':
    unittest.main()
