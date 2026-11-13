"""Exercise actual person, membership and household navigation on the built dataset."""
from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]

def main() -> None:
    db = duckdb.connect(str(ROOT / 'data/derived/nids.duckdb'), read_only=True)
    statements = db.extract_statements((ROOT / 'docs/queries.sql').read_text())
    for statement in statements:
        db.execute(statement).fetchall()
    # Force label decoding over the full tables, including nulls and unlabelled codes.
    db.execute('''SELECT sum(length(best_gen_label)),sum(length(best_race_label)),
        sum(length(best_edu_label)),sum(length(empl_stat_label)) FROM person_profile''').fetchone()
    db.execute('''SELECT sum(length(r_gen_label)),sum(length(r_pres_label)),
        sum(length(r_relhead_label)) FROM membership_profile''').fetchone()
    assert db.execute('SELECT count(*) FROM person_profile WHERE pid=314585').fetchone()[0] == 4
    assert db.execute("SELECT count(*) FROM person_profile WHERE wave=4 AND best_gen=-9 AND best_gen_label='Unlabelled code -9'").fetchone()[0] == 15
    assert db.execute('SELECT count(*) FROM person_profile WHERE best_gen IS NULL AND best_gen_label IS NOT NULL').fetchone()[0] == 0
    assert db.execute('''SELECT count(*) FROM (SELECT wave,pid FROM person_profile
        GROUP BY ALL HAVING count(*)>1)''').fetchone()[0] == 0
    assert db.execute('''SELECT count(*) FROM (SELECT wave,hhid,pid FROM membership_profile
        GROUP BY ALL HAVING count(*)>1)''').fetchone()[0] == 0
    assert db.execute('SELECT count(*) FROM membership_profile WHERE wave=4 AND hhid=407986').fetchone()[0] == 4
    edges = db.execute('SELECT count(*),sum(shared_residents) FROM household_transitions WHERE from_wave=1 AND from_hhid=101028').fetchone()
    assert edges == (4,16), edges
    print(f'PASS: all {len(statements)} documented SQL examples; full-table label decoding; missing/unlabelled codes; person and household navigation; four-way continuity example')
    db.close()

if __name__ == '__main__':
    main()
