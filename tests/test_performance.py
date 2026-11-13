"""Preservation checks for faster data reads and table-only pagination."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from explorer.app import create_app
from explorer.data import Dataset


class PaginationTests(unittest.TestCase):
    def test_page_labels_match_original_profile_in_every_wave(self) -> None:
        with Dataset() as data:
            for wave in range(1,5):
                rows=data.db.execute('''SELECT p.pid,p.best_age_yrs,p.best_gen_label,p.best_edu_label,p.empl_stat_label,
                    p.hhid,p.ind_outcome,p.has_link_record,p.has_admin_record,h.hhsizer,h.hhincome
                    FROM person_profile p LEFT JOIN household_wave h USING(wave,hhid)
                    WHERE p.wave=? ORDER BY p.pid LIMIT 120''',[wave]).fetchall()
                self.assertEqual(data.people(wave,120),[data.person_from_row(wave,row) for row in rows])

    def test_trajectory_pages_are_not_cacheable_and_reject_invalid_page(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            client=create_app(Path(root)/'cohorts.sqlite').test_client()
            page=client.get('/trajectories/people?wave=1&employment=3&page=2')
            self.assertEqual(page.status_code,200)
            self.assertEqual(page.headers['Cache-Control'],'no-store')
            self.assertLessEqual(len(page.get_json()['people']),40)
            self.assertEqual(client.get('/trajectories/people?wave=1&page=0').status_code,400)

    def test_connections_do_not_share_cohort_members(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            path=Path(root)/'cohorts.sqlite'
            groups={'a'*32:{314585,760135},'b'*32:{301013}}
            with closing(sqlite3.connect(path)) as connection:
                connection.execute('CREATE TABLE cohorts (id TEXT PRIMARY KEY,name TEXT NOT NULL COLLATE NOCASE UNIQUE,'
                                   'baseline TEXT NOT NULL,members TEXT NOT NULL,member_count INTEGER NOT NULL,created TEXT NOT NULL)')
                for identifier,people in groups.items():
                    connection.execute('INSERT INTO cohorts VALUES(?,?,?,?,?,?)',[identifier,identifier[0],
                                       json.dumps({'wave':1,'filters':[]}),json.dumps(sorted(people)),len(people),'2026-01-01'])
                connection.commit()
            app=create_app(path)  # migrates the two saved cohorts to snapshots

            def members(identifier: str) -> set[int]:
                with app.test_client() as client:
                    response=client.get('/trajectories/people',query_string={'cohort':identifier})
                    self.assertEqual(response.status_code,200)
                    return {pid for pid,_ in response.get_json()['people']}

            order=['a'*32,'b'*32,'b'*32,'a'*32]
            with ThreadPoolExecutor(max_workers=2) as pool:
                actual=list(pool.map(members,order))
            # Person 760135 has no wave-1 record: the trajectories follow only the members observed at the baseline.
            followed={'a'*32:{314585},'b'*32:{301013}}
            self.assertEqual(actual,[followed[identifier] for identifier in order])


if __name__=='__main__':
    unittest.main()
