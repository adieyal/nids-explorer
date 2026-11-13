"""Preservation checks for faster data reads and table-only pagination."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import tempfile
import unittest

from explorer.app import create_app
from explorer.data import Dataset, Filters
from explorer.saved import CohortStore


class PaginationTests(unittest.TestCase):
    def test_page_labels_match_original_profile_in_every_wave(self) -> None:
        with Dataset() as data:
            for wave in range(1,5):
                rows=data.db.execute('''SELECT p.pid,p.best_age_yrs,p.best_gen_label,p.best_edu_label,p.empl_stat_label,
                    p.hhid,p.ind_outcome,p.has_link_record,p.has_admin_record,h.hhsizer,h.hhincome
                    FROM person_profile p LEFT JOIN household_wave h USING(wave,hhid)
                    WHERE p.wave=? ORDER BY p.pid LIMIT 120''',[wave]).fetchall()
                self.assertEqual(data.people(Filters(wave=wave),120),[data.person_from_row(wave,row) for row in rows])

    def test_cohort_pagination_fragment_matches_full_page_without_diagram(self) -> None:
        client=create_app().test_client()
        url='/cohort?wave=1&employment=3&follow_wave=2&state=unemployed&page=2'
        full=client.get(url)
        fragment=client.get(url,headers={'X-NIDS-Fragment':'cohort-people'})
        self.assertEqual(fragment.status_code,200)
        self.assertIn('X-NIDS-Fragment',fragment.headers['Vary'])
        self.assertEqual(fragment.headers['Cache-Control'],'no-store')
        section=re.search(r'<section id="cohort-people">.*?</nav></section>',full.data.decode(),re.S).group()
        self.assertEqual(fragment.data.decode().strip(),section)
        self.assertNotIn(b'trajectory-data',fragment.data)
        self.assertLess(len(fragment.data),30_000)
        self.assertEqual(client.get('/cohort?wave=1&page=0',headers={'X-NIDS-Fragment':'cohort-people'}).status_code,400)

    def test_cached_histories_and_connections_do_not_share_cohort_members(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'cohorts.sqlite'
            store=CohortStore(path)
            groups=[store.save('A',Filters(wave=1),(314585,760135)),store.save('B',Filters(wave=1),(301013,))]
            app=create_app(path)

            def members(index: int) -> set[int]:
                with app.test_client() as client:
                    response=client.get('/cohort',query_string={'cohort_id':groups[index].summary.identifier},
                        headers={'X-NIDS-Fragment':'cohort-people'})
                    self.assertEqual(response.status_code,200)
                    return {int(pid) for pid in re.findall(r'/people/(\d+)\?',response.data.decode())}

            with ThreadPoolExecutor(max_workers=2) as pool:
                actual=list(pool.map(members,[0,1,1,0]))
            self.assertEqual(actual,[set(groups[i].members) for i in (0,1,1,0)])


if __name__=='__main__':
    unittest.main()
