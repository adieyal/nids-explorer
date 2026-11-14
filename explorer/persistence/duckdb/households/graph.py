"""SQL fragments for the household graph (docs/design/phase6.md §9.1).

Rule matching, derived concepts and relation concepts all read households and relatives through these, so the
definitions of "resident", "continues" and "the relative's person ID" are written once. Each constant is a complete
`SELECT` that can be wrapped as a subquery or a CTE.
"""

from __future__ import annotations

RESIDENT_SQL = 'SELECT wave, pid, hhid FROM person_wave WHERE is_resident'
"""`wave, pid, hhid`: each person's resident household in each wave. Nobody is resident in two households in a wave."""

LINKS_SQL = """
WITH residents AS (
    SELECT DISTINCT wave, hhid, pid FROM household_membership WHERE r_pres = 1 AND hhid > 0 AND pid > 0
), sizes AS (
    SELECT wave, hhid, count(*) AS residents FROM residents GROUP BY ALL
), overlap AS (
    SELECT a.wave AS first_wave, a.hhid AS first_hhid, b.wave AS second_wave, b.hhid AS second_hhid,
           count(*) AS shared
    FROM residents a JOIN residents b ON a.pid = b.pid AND a.wave < b.wave
    GROUP BY ALL
), successor AS (
    SELECT first_wave, first_hhid, second_wave, arg_max(second_hhid, (shared, -second_hhid)) AS second_hhid
    FROM overlap GROUP BY ALL
), predecessor AS (
    SELECT second_wave, second_hhid, first_wave, arg_max(first_hhid, (shared, -first_hhid)) AS first_hhid
    FROM overlap GROUP BY ALL
)
SELECT o.first_wave, o.first_hhid, o.second_wave, o.second_hhid, o.shared,
       f.residents AS first_residents, s.residents AS second_residents,
       su.second_hhid IS NOT NULL AND pr.first_hhid IS NOT NULL AS continues
FROM overlap o
JOIN sizes f ON f.wave = o.first_wave AND f.hhid = o.first_hhid
JOIN sizes s ON s.wave = o.second_wave AND s.hhid = o.second_hhid
LEFT JOIN successor su
    ON su.first_wave = o.first_wave AND su.first_hhid = o.first_hhid AND su.second_wave = o.second_wave
   AND su.second_hhid = o.second_hhid
LEFT JOIN predecessor pr
    ON pr.second_wave = o.second_wave AND pr.second_hhid = o.second_hhid AND pr.first_wave = o.first_wave
   AND pr.first_hhid = o.first_hhid
"""
"""`first_wave, first_hhid, second_wave, second_hhid, shared, first_residents, second_residents, continues` for every
pair of households in two waves (`first_wave < second_wave`) that share a resident (`r_pres = 1` roster rows).
`continues` is §3.1: each household is the other's best match by shared residents, ties to the lower hhid."""

KIN_SQL = """
WITH roster AS (
    SELECT wave, pid,
           arg_min(r_mthpid, hhid) FILTER (WHERE r_pres = 1) AS mother_field,
           arg_min(r_fthpid, hhid) FILTER (WHERE r_pres = 1) AS father_field,
           arg_min(r_parhpid, hhid) FILTER (WHERE r_pres = 1) AS partner_field,
           arg_min(r_parhpid, (r_pres IS DISTINCT FROM 1, hhid, r_parhpid)) FILTER (WHERE r_parhpid > 100)
               AS partner_pid
    FROM household_membership WHERE pid > 0 GROUP BY wave, pid
)
SELECT p.wave, p.pid, 'mother' AS relative, p.best_mthpid::BIGINT AS kin_pid,
       CASE WHEN r.mother_field <= 100 THEN r.mother_field END::BIGINT AS roster_code,
       CASE WHEN p.best_mthpid IS NOT NULL THEN 'individual_derived.best_mthpid'
            ELSE 'household_membership.r_mthpid' END AS source
FROM person_wave p LEFT JOIN roster r USING (wave, pid)
UNION ALL
SELECT p.wave, p.pid, 'father', p.best_fthpid::BIGINT,
       CASE WHEN r.father_field <= 100 THEN r.father_field END::BIGINT,
       CASE WHEN p.best_fthpid IS NOT NULL THEN 'individual_derived.best_fthpid'
            ELSE 'household_membership.r_fthpid' END
FROM person_wave p LEFT JOIN roster r USING (wave, pid)
UNION ALL
SELECT p.wave, p.pid, 'partner', r.partner_pid::BIGINT,
       CASE WHEN r.partner_field <= 100 THEN r.partner_field END::BIGINT,
       'household_membership.r_parhpid'
FROM person_wave p LEFT JOIN roster r USING (wave, pid)
"""
"""`wave, pid, relative, kin_pid, roster_code, source` for every person-wave and relative (§2.3). The relative is the
person's `best_mthpid` or `best_fthpid`; the partner is the first `r_parhpid` above 100 on their roster rows, resident
row first, then ascending hhid. `kin_pid` is NULL when none is recorded. `roster_code` is the resident row's code
(77 absent, 44 deceased, partner 0, 66) when its field holds a code rather than an ID, else NULL."""
