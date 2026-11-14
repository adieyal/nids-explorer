"""Reads a person's mother, father and partner in each wave from DuckDB (docs/design/phase6.md §1.3, §2.3).

Mother and father are `best_mthpid`/`best_fthpid`; the partner is `r_parhpid` > 100 on the person's resident roster
row, else on their other roster rows in ascending hhid order. Roster codes (77 absent, 44 deceased, partner 0, 66)
come from the resident row.
"""

from __future__ import annotations

from collections import defaultdict

import duckdb

from explorer.modules.kinship import Relative, RelativeLink

LARGEST_CODE = 100  # roster relative fields hold person IDs above this and codes at or below it
DEATH_OUTCOMES = (6, 8, 9)  # household_deceased, deceased_this_wave, deceased_prior_wave
DERIVED = 'individual_derived'
ROSTER = 'household_membership'


def roster_code(value: int | None) -> int | None:
    return value if value is not None and value <= LARGEST_CODE else None


class DuckDbRelatives:
    def __init__(self, connection: duckdb.DuckDBPyConnection) -> None:
        self._connection = connection

    def relatives(self, pid: int) -> tuple[tuple[int, int | None, tuple[RelativeLink, ...]], ...]:
        with self._connection.cursor() as cursor:
            records = cursor.execute(
                """SELECT wave, CASE WHEN is_resident THEN hhid END, best_mthpid, best_fthpid
                FROM person_wave WHERE pid = $pid ORDER BY wave""",
                {'pid': pid},
            ).fetchall()
            roster_rows = cursor.execute(
                """SELECT wave, r_pres, r_mthpid, r_fthpid, r_parhpid FROM household_membership WHERE pid = $pid
                ORDER BY wave, r_pres IS DISTINCT FROM 1, hhid""",
                {'pid': pid},
            ).fetchall()
            rosters: defaultdict[int, list[tuple[int | None, int | None, int | None, int | None]]] = defaultdict(list)
            for wave, *fields in roster_rows:
                rosters[int(wave)].append((fields[0], fields[1], fields[2], fields[3]))
            partners = {
                wave: next((row[3] for row in rows if row[3] is not None and row[3] > LARGEST_CODE), None)
                for wave, rows in rosters.items()
            }
            kin = {value for _, _, mother, father in records for value in (mother, father) if value is not None}
            kin.update(partner for partner in partners.values() if partner is not None)
            situation = self._situation(cursor, frozenset(kin))
        found = []
        for wave, hhid, mother, father in records:
            resident = next((row for row in rosters.get(wave, ()) if row[0] == 1), None)
            codes: tuple[int | None, ...] = (
                (None, None, None) if resident is None else tuple(roster_code(value) for value in resident[1:])
            )
            candidates = (
                (
                    Relative.MOTHER,
                    mother,
                    codes[0],
                    f'{DERIVED}.best_mthpid' if mother is not None else f'{ROSTER}.r_mthpid',
                ),
                (
                    Relative.FATHER,
                    father,
                    codes[1],
                    f'{DERIVED}.best_fthpid' if father is not None else f'{ROSTER}.r_fthpid',
                ),
                (Relative.PARTNER, partners.get(wave), codes[2], f'{ROSTER}.r_parhpid'),
            )
            links = []
            for relative, linked, code, source in candidates:
                if linked is None and code is None:
                    continue
                relative_hhid, deceased = situation.get((linked, wave), (None, False))
                links.append(RelativeLink(relative, linked, code, relative_hhid, deceased, source))
            found.append((int(wave), hhid, tuple(links)))
        return tuple(found)

    @staticmethod
    def _situation(
        cursor: duckdb.DuckDBPyConnection, pids: frozenset[int]
    ) -> dict[tuple[int | None, int], tuple[int | None, bool]]:
        """(pid, wave) -> the person's resident household, and whether their outcome is a death, for every wave in
        which they have a record or an outcome."""
        if not pids:
            return {}
        rows = cursor.execute(
            f"""WITH wanted AS (SELECT unnest($pids::BIGINT[]) AS pid),
            known AS (
                SELECT pid, wave FROM person_wave WHERE pid IN (SELECT pid FROM wanted)
                UNION SELECT pid, wave FROM link_person_wave WHERE pid IN (SELECT pid FROM wanted)
            )
            SELECT k.pid, k.wave, CASE WHEN p.is_resident THEN p.hhid END,
                   coalesce(l.ind_outcome IN {DEATH_OUTCOMES}, false)
            FROM known k LEFT JOIN person_wave p USING (pid, wave) LEFT JOIN link_person_wave l USING (pid, wave)""",
            {'pids': sorted(pids)},
        ).fetchall()
        return {(int(pid), int(wave)): (hhid, bool(deceased)) for pid, wave, hhid, deceased in rows}
