"""Built-in domains and their cards, checked against independent survey queries and the JSON API."""

from pathlib import Path
import tempfile
import unittest

from explorer.app import create_app
from explorer.composition import build_concepts, build_distributions, build_domains, connect
from explorer.modules.concepts import SurveyModule
from explorer.modules.domains import ConceptCard, Domain
from tests.user_concepts import temp_store_path

# create_app() migrates its store, so the tests never use the real data/cohorts.sqlite.
_STORE_DIR = tempfile.TemporaryDirectory()


def tearDownModule() -> None:
    _STORE_DIR.cleanup()


def store() -> Path:
    return Path(_STORE_DIR.name) / 'cohorts.sqlite'


class DomainTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.connection = connect()
        cls.concepts = build_concepts(cls.connection, temp_store_path())
        cls.directory = tempfile.TemporaryDirectory()
        store = Path(cls.directory.name) / 'cohorts.sqlite'
        cls.domains = build_domains(cls.concepts, build_distributions(cls.connection, cls.concepts), store)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.connection.close()
        cls.directory.cleanup()

    def cards(self, domain: Domain, wave: int, pid: int, hhid: int | None) -> tuple[ConceptCard, ...]:
        keys = self.domains.get_domain(domain).concepts
        return tuple(self.domains.card(key, wave, pid=pid, hhid=hhid, persons=None, cohort_name=None) for key in keys)

    def scalar(self, sql: str) -> object:
        row = self.connection.execute(sql).fetchone()
        assert row is not None
        return row[0]

    def test_six_domains_list_sixteen_curated_concepts(self) -> None:
        definitions = self.domains.definitions()
        self.assertEqual([definition.key for definition in definitions], list(Domain))
        keys = [key for definition in definitions for key in definition.concepts]
        self.assertEqual(len(set(keys)), 16)
        self.assertLessEqual(set(keys), {concept.key for concept in self.concepts.list_concepts()})

    def test_income_percentile_matches_sql_and_households_are_not_duplicated(self) -> None:
        card = self.cards(Domain.FINANCES, 4, 314585, 407986)[0]
        n, below, equal, middle = self.connection.execute("""SELECT count(*), count(*) FILTER (WHERE hhincome < 1670),
            count(*) FILTER (WHERE hhincome = 1670), median(hhincome)
            FROM household_derived WHERE wave = 4 AND hhincome >= 0""").fetchone()
        assert card.numeric is not None and card.numeric.percentile is not None
        self.assertEqual((card.numeric.count, card.total, card.numeric.median), (n, 11895, middle))
        self.assertAlmostEqual(card.numeric.percentile, 100 * (below + equal / 2) / n)
        self.assertEqual(card.value, 1670.0)

    def test_categories_have_frequency_not_percentiles_and_all_responses_accounted(self) -> None:
        card = self.cards(Domain.EDUCATION, 4, 314585, 407986)[0]
        total, same = self.connection.execute("""SELECT count(*), count(*) FILTER (WHERE best_edu = 25)
            FROM individual_derived WHERE wave = 4 AND best_edu >= 0""").fetchone()
        assert card.same_percent is not None
        self.assertEqual(card.total - card.excluded, total)
        self.assertAlmostEqual(card.same_percent, 100 * same / total)
        self.assertIsNone(card.numeric)
        self.assertEqual(sum(bar.count for bar in card.categories), total)
        self.assertAlmostEqual(sum(bar.percent for bar in card.categories), 100)
        self.assertEqual(sum(bar.current for bar in card.categories), 1)

    def test_missing_pay_and_uncollected_wealth_do_not_become_zero_or_ranks(self) -> None:
        pay = self.cards(Domain.WORK, 4, 314585, 407986)[2]
        self.assertFalse(pay.available)
        assert pay.numeric is not None
        self.assertIsNone(pay.numeric.percentile)
        wealth = self.cards(Domain.FINANCES, 1, 314585, 101012)[2]
        self.assertFalse(wealth.available)
        self.assertIsNone(wealth.numeric)
        self.assertIsNone(wealth.source)
        self.assertIn('Not collected', wealth.value)

    def test_negative_net_worth_is_retained(self) -> None:
        pid = self.scalar("""SELECT pid FROM individual_derived
            WHERE wave = 4 AND pi_net_worth_i < 0 AND pi_net_worth_i NOT IN (-9, -8, -5, -3) ORDER BY pid LIMIT 1""")
        assert isinstance(pid, int)
        card = self.cards(Domain.FINANCES, 4, pid, None)[2]
        self.assertTrue(card.available)
        assert isinstance(card.value, float)
        self.assertLess(card.value, 0)
        assert card.numeric is not None
        self.assertIsNotNone(card.numeric.percentile)
        expected = self.scalar("""SELECT count(*) FROM individual_derived WHERE wave = 4
            AND pi_net_worth_i IS NOT NULL AND pi_net_worth_i NOT IN (-9, -8, -5, -3)""")
        self.assertEqual(card.numeric.count, expected)

    def test_household_concepts_without_a_household_say_so(self) -> None:
        income = self.cards(Domain.FINANCES, 4, 314585, None)[0]
        self.assertEqual((income.value, income.available), ('No household selected', False))
        self.assertEqual(income.explanation, 'No unambiguous household selected.')
        self.assertEqual(income.total, self.scalar('SELECT count(*) FROM household_derived WHERE wave = 4'))

    def test_child_health_uses_child_comparison_group(self) -> None:
        card = self.cards(Domain.HEALTH, 4, 760135, 407986)[0]
        assert card.source is not None
        self.assertEqual(card.source.module, SurveyModule.CHILD)
        self.assertIn('child questionnaire', card.population)
        expected = self.scalar('SELECT count(*) FROM child WHERE wave = 4 AND c_hldes IN (1, 2, 3, 4, 5)')
        self.assertEqual(card.total - card.excluded, expected)

    def test_saved_cohort_limits_the_comparison_and_names_it(self) -> None:
        first = self.domains.get_domain(Domain.FINANCES).concepts[0]
        card = self.domains.card(
            first, 4, pid=314585, hhid=407986, persons=frozenset({314585, 760135}), cohort_name='Family'
        )
        assert card.numeric is not None
        self.assertEqual((card.numeric.count, card.numeric.percentile), (1, 50))
        self.assertTrue(card.population.startswith('Saved cohort “Family” · Wave 4'))

    def test_six_domains_render_across_all_releases(self) -> None:
        client = create_app(store()).test_client()
        sizes = {definition.key: len(definition.concepts) for definition in self.domains.definitions()}
        for wave in range(1, 5):
            for domain in Domain:
                with self.subTest(wave=wave, domain=domain):
                    response = client.get(f'/people/314585?wave={wave}&domain={domain}')
                    self.assertEqual(response.status_code, 200)
                    data = response.get_json()['data']
                    self.assertEqual(data['selected_domain'], domain.value)
                    self.assertEqual(data['navigation_context']['domain'], domain.value)
                    self.assertEqual(len(data['domain_indicators']), sizes[domain])
                    self.assertNotIn('indicator_cards', data)
        self.assertEqual(client.get('/people/314585?domain=invalid').status_code, 400)

    def test_benchmarks_ignore_overview_filters_and_raw_fields_remain_available(self) -> None:
        client = create_app(store()).test_client()
        cell = '/people/314585/timeline?domain=finances&cell=household_income'
        plain = client.get(cell).get_json()['detail']['card']
        filtered = client.get(f'{cell}&age_min=130&gender=1').get_json()['detail']['card']
        self.assertAlmostEqual(plain['numeric']['percentile'], 15.0, places=0)
        self.assertEqual(filtered['numeric'], plain['numeric'])
        raw = client.get('/people/314585?domain=work&module=adult&field=em1hrs').get_json()['data']
        self.assertEqual(
            (raw['selected_domain'], raw['selected_module'], raw['field_search']), ('work', 'adult', 'em1hrs')
        )
        self.assertEqual([field['variable_id'] for field in raw['fields']], ['4:adult:w4_a_em1hrs'])


if __name__ == '__main__':
    unittest.main()
