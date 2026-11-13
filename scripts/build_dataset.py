"""Build a labelled longitudinal DuckDB dataset from the preserved Stata releases."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
from typing import TypedDict

import duckdb
import pandas as pd
import pyreadstat

ROOT = Path(__file__).resolve().parents[1]
RAW = ROOT / 'data/raw/dropbox'
OUT = ROOT / 'data/derived'
MODULES = {
    'Admin': 'admin', 'Adult': 'adult', 'Child': 'child', 'Proxy': 'proxy',
    'indderived': 'individual_derived', 'hhderived': 'household_derived',
    'HHQuestionnaire': 'household_questionnaire', 'HouseholdRoster': 'household_membership',
}

class VariableRecord(TypedDict):
    wave: int
    source_file: str
    source_variable: str
    variable: str
    label: str
    value_labels: str
    tagged_missing_values: str

class CatalogRecord(VariableRecord):
    module: str

class SourceInventory(TypedDict):
    wave: int
    module: str
    rows: int
    columns: int
    source_file: str

def quote(identifier: str) -> str:
    return '"' + identifier.replace('"', '""') + '"'

def read_stata(path: Path) -> tuple[pd.DataFrame, list[VariableRecord]]:
    """Keep numerical codes; store labels separately, including negative codes."""
    match = re.search(r'_W(\d)_', path.name)
    if match is None:
        raise ValueError(f'No wave in filename: {path}')
    wave = int(match.group(1))
    frame, metadata = pyreadstat.read_dta(path, apply_value_formats=False, user_missing=True)
    records: list[VariableRecord] = [dict(wave=wave, source_file=str(path.relative_to(ROOT)),
                    source_variable=column, variable=re.sub(r'^w\d_', '', column),
                    label=metadata.column_names_to_labels.get(column) or '',
                    value_labels=json.dumps({str(code): label for code, label in metadata.variable_value_labels.get(column, {}).items()}),
                    tagged_missing_values=json.dumps(metadata.missing_user_values.get(column, [])))
               for column in frame.columns]
    return frame, records

def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database', type=Path, default=OUT / 'nids.duckdb',
                        help='DuckDB file to write (default: data/derived/nids.duckdb). The file is built beside it and renamed into place.')
    parser.add_argument('--no-exports', action='store_true',
                        help='Skip the Parquet, CSV and validation.json files in data/derived; use when building a database to compare before swapping it in.')
    arguments = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    database = arguments.database.resolve()
    partial = database.with_suffix('.build.duckdb')
    partial.unlink(missing_ok=True)
    connection = duckdb.connect(str(partial))
    connection.execute("SET memory_limit='3GB'")
    connection.execute('SET threads=2')
    connection.execute('CREATE SCHEMA source')
    dictionary: list[CatalogRecord] = []
    module_tables: dict[str, list[str]] = {module: [] for module in MODULES.values()}
    inventory: list[SourceInventory] = []
    for wave in range(1, 5):
        for prefix, module in MODULES.items():
            candidates = list((RAW / f'wave{wave}').glob(f'{prefix}_W{wave}_*.dta'))
            if len(candidates) != 1:
                raise ValueError(f'Expected one {prefix} Stata file for wave {wave}: {candidates}')
            path = candidates[0]
            frame, records = read_stata(path)
            dictionary.extend(dict(record, module=module) for record in records)
            table = f'{module}_w{wave}'
            connection.register('input_frame', frame)
            connection.execute(f'CREATE TABLE source.{table} AS SELECT * FROM input_frame')
            connection.unregister('input_frame')
            columns = [f'{quote(c)} AS {quote(c.removeprefix(f"w{wave}_"))}' for c in frame]
            connection.execute(f'CREATE VIEW source.{table}_normal AS SELECT {wave}::SMALLINT AS wave, {", ".join(columns)} FROM source.{table}')
            module_tables[module].append(f'source.{table}_normal')
            inventory.append(dict(wave=wave, module=module, rows=len(frame), columns=len(frame.columns), source_file=str(path.relative_to(ROOT))))
            print(f'{module} wave {wave}: {len(frame):,} rows', flush=True)
    for module, tables in module_tables.items():
        connection.execute(f'CREATE TABLE {module} AS ' + ' UNION ALL BY NAME '.join(f'SELECT * FROM {table}' for table in tables))
    # The newest downloaded link file covers all four releases, including attrition.
    link_path = next((RAW / 'wave4').glob('Link_File_W4_*.dta'))
    frame, records = read_stata(link_path)
    dictionary.extend(dict(record, module='link') for record in records)
    connection.register('input_frame', frame)
    connection.execute('CREATE TABLE link AS SELECT * FROM input_frame')
    connection.unregister('input_frame')
    connection.execute('CREATE TABLE link_person_wave AS ' + ' UNION ALL '.join(
        f'SELECT pid, {wave}::SMALLINT wave, w{wave}_hhid AS link_hhid, w{wave}_questionnaire AS questionnaire, w{wave}_hh_outcome AS hh_outcome, w{wave}_ind_outcome AS ind_outcome FROM link WHERE w{wave}_hhid IS NOT NULL OR w{wave}_ind_outcome IS NOT NULL OR w{wave}_hh_outcome IS NOT NULL'
        for wave in range(1, 5)))
    person_modules = ['admin', 'adult', 'child', 'proxy', 'individual_derived']
    for module in person_modules:
        duplicates = connection.execute(f'SELECT count(*) FROM (SELECT wave,pid FROM {module} GROUP BY ALL HAVING count(*)>1)').fetchone()[0]
        if duplicates:
            raise ValueError(f'{module} has {duplicates} duplicate person-wave keys')
    connection.execute('CREATE TABLE person_wave_keys AS ' + ' UNION '.join(
        f'SELECT wave,pid FROM {module}' for module in person_modules + ['household_membership', 'link_person_wave']))
    connection.execute('''CREATE TABLE person_wave AS
        SELECT k.wave, k.pid::BIGINT AS pid,
               CASE WHEN l.link_hhid>0 THEN l.link_hhid::BIGINT END AS hhid,
               l.questionnaire, l.hh_outcome, l.ind_outcome,
               l.pid IS NOT NULL AS has_link_record,
               a.pid IS NOT NULL AS has_admin_record,
               r.pid IS NOT NULL AS is_resident,
               d.* EXCLUDE (wave,pid,hhid)
        FROM person_wave_keys k
        LEFT JOIN link_person_wave l USING(wave,pid)
        LEFT JOIN admin a USING(wave,pid)
        LEFT JOIN (SELECT DISTINCT wave,pid FROM household_membership WHERE r_pres=1) r USING(wave,pid)
        LEFT JOIN individual_derived d USING(wave,pid)''')
    connection.execute('''CREATE TABLE persons AS
        SELECT pid, min(wave) AS first_evidence_wave, max(wave) AS last_evidence_wave,
               count(*) AS waves_with_evidence
        FROM person_wave GROUP BY pid''')
    connection.execute('''CREATE TABLE household_wave AS
        SELECT coalesce(q.wave,d.wave) AS wave, coalesce(q.hhid,d.hhid)::BIGINT AS hhid,
               d.* EXCLUDE(wave,hhid), q.* EXCLUDE(wave,hhid)
        FROM household_derived d FULL OUTER JOIN household_questionnaire q USING(wave,hhid)''')
    connection.execute('''CREATE TABLE household_transitions AS
        WITH residents AS (
            SELECT DISTINCT wave, hhid, pid FROM household_membership WHERE r_pres=1 AND hhid>0 AND pid>0
        ), sizes AS (SELECT wave, hhid, count(*) AS residents FROM residents GROUP BY ALL)
        SELECT a.wave AS from_wave, a.hhid::BIGINT AS from_hhid,
               b.wave AS to_wave, b.hhid::BIGINT AS to_hhid,
               count(*) AS shared_residents, sa.residents AS from_residents, sb.residents AS to_residents,
               count(*)::DOUBLE/sa.residents AS share_of_origin,
               count(*)::DOUBLE/sb.residents AS share_of_destination
        FROM residents a JOIN residents b ON a.pid=b.pid AND b.wave=a.wave+1
        JOIN sizes sa ON sa.wave=a.wave AND sa.hhid=a.hhid
        JOIN sizes sb ON sb.wave=b.wave AND sb.hhid=b.hhid
        GROUP BY a.wave,a.hhid,b.wave,b.hhid,sa.residents,sb.residents''')
    dictionary_frame = pd.DataFrame(dictionary)
    connection.register('dictionary_frame', dictionary_frame)
    connection.execute('CREATE TABLE variable_dictionary AS SELECT * FROM dictionary_frame')
    label_fields = ['best_gen', 'best_race', 'best_edu', 'empl_stat']
    label_select = ', '.join(f'COALESCE(json_extract_string(v{i}.value_labels, \'$."\' || CAST(p.{field} AS BIGINT)::VARCHAR || \'"\'), \'Unlabelled code \' || CAST(p.{field} AS BIGINT)::VARCHAR) AS {field}_label' for i, field in enumerate(label_fields))
    label_joins = ' '.join(f"LEFT JOIN variable_dictionary v{i} ON v{i}.wave=p.wave AND v{i}.module='individual_derived' AND v{i}.variable='{field}'" for i, field in enumerate(label_fields))
    # Tables, not views: the label joins and JSON lookups cost more than the rows. Sorted for pid and household lookups; no indexes (they did not help).
    connection.execute(f'CREATE TABLE person_profile AS SELECT p.*, {label_select} FROM person_wave p {label_joins} ORDER BY p.pid, p.wave')
    roster_labels = ['r_pres', 'r_relhead', 'r_gen']
    roster_select = ', '.join(f'COALESCE(json_extract_string(v{i}.value_labels, \'$."\' || CAST(m.{field} AS BIGINT)::VARCHAR || \'"\'), \'Unlabelled code \' || CAST(m.{field} AS BIGINT)::VARCHAR) AS {field}_label' for i, field in enumerate(roster_labels))
    roster_joins = ' '.join(f"LEFT JOIN variable_dictionary v{i} ON v{i}.wave=m.wave AND v{i}.module='household_membership' AND v{i}.variable='{field}'" for i, field in enumerate(roster_labels))
    connection.execute(f'CREATE TABLE membership_profile AS SELECT m.*, {roster_select} FROM household_membership m {roster_joins} ORDER BY m.wave, m.hhid, m.pid')
    checks: dict[str, int] = {}
    for table, keys in [('person_wave','wave,pid'),('persons','pid'),('household_wave','wave,hhid'),('household_membership','wave,hhid,pid'),('link','pid')]:
        checks[f'{table}_duplicate_keys'] = connection.execute(f'SELECT count(*) FROM (SELECT {keys} FROM {table} GROUP BY ALL HAVING count(*)>1)').fetchone()[0]
        if checks[f'{table}_duplicate_keys']:
            raise ValueError(f'Non-unique key in {table}')
    checks['person_profile_rows'] = connection.execute('SELECT count(*) FROM person_profile').fetchone()[0]
    assert checks['person_profile_rows'] == connection.execute('SELECT count(*) FROM person_wave').fetchone()[0], 'person_profile must keep one row per person-wave'
    checks['membership_profile_rows'] = connection.execute('SELECT count(*) FROM membership_profile').fetchone()[0]
    assert checks['membership_profile_rows'] == connection.execute('SELECT count(*) FROM household_membership').fetchone()[0], 'membership_profile must keep one row per roster entry'
    checks['resident_flag_disagreements'] = connection.execute('SELECT count(*) FROM person_wave p WHERE p.is_resident <> EXISTS(SELECT 1 FROM household_membership m WHERE m.wave=p.wave AND m.pid=p.pid AND m.r_pres=1)').fetchone()[0]
    assert checks['resident_flag_disagreements'] == 0
    checks['membership_rows_preserved'] = connection.execute('SELECT count(*) FROM household_membership').fetchone()[0]
    assert checks['membership_rows_preserved'] == sum(int(x['rows']) for x in inventory if x['module']=='household_membership')
    checks['membership_without_person_wave'] = connection.execute('SELECT count(*) FROM household_membership m ANTI JOIN person_wave p USING(wave,pid)').fetchone()[0]
    assert checks['membership_without_person_wave'] == 0
    checks['resident_multiple_households_person_waves'] = connection.execute('SELECT count(*) FROM (SELECT wave,pid FROM household_membership WHERE r_pres=1 GROUP BY ALL HAVING count(DISTINCT hhid)>1)').fetchone()[0]
    checks['membership_person_waves_with_multiple_roster_households'] = connection.execute('SELECT count(*) FROM (SELECT wave,pid FROM household_membership GROUP BY ALL HAVING count(DISTINCT hhid)>1)').fetchone()[0]
    checks['link_hhid_admin_disagreements'] = connection.execute('SELECT count(*) FROM person_wave p JOIN admin a USING(wave,pid) WHERE p.hhid>0 AND a.hhid>0 AND p.hhid<>a.hhid').fetchone()[0]
    checks['membership_household_without_questionnaire'] = connection.execute('SELECT count(*) FROM household_membership m ANTI JOIN household_wave h USING(wave,hhid)').fetchone()[0]
    counts = {table: connection.execute(f'SELECT count(*) FROM {table}').fetchone()[0] for table in ['persons','person_wave','household_wave','household_membership','household_transitions','variable_dictionary']}
    profile = connection.execute('''SELECT p.wave, count(*) person_waves, count(DISTINCT p.hhid) link_households,
        count(*) FILTER(WHERE ind_outcome=1) successful_individuals,
        count(*) FILTER(WHERE hhid IS NULL) without_link_household
        FROM person_wave p GROUP BY wave ORDER BY wave''').fetchdf()
    report = dict(counts=counts, checks=checks, source_inventory=inventory, wave_summary=profile.to_dict(orient='records'))
    if not arguments.no_exports:
        dictionary_frame.to_csv(OUT / 'variable_dictionary.csv', index=False)
        profile.to_csv(OUT / 'wave_summary.csv', index=False)
        for table in ['persons','person_wave','household_wave','household_membership','household_transitions','adult','child','proxy','admin','variable_dictionary']:
            connection.execute(f"COPY {table} TO '{OUT / (table + '.parquet')}' (FORMAT PARQUET, COMPRESSION ZSTD)")
        (OUT / 'validation.json').write_text(json.dumps(report, indent=2) + '\n')
    connection.execute('CHECKPOINT')
    connection.close()
    partial.replace(database)
    print(json.dumps(dict(counts=counts, checks=checks), indent=2))

if __name__ == '__main__':
    main()
