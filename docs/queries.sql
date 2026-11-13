-- Open data/derived/nids.duckdb read-only. Person 314585 is a real demonstration record.

-- Follow the same individual through available waves, with category labels.
SELECT wave, pid, hhid, best_age_yrs AS age, best_gen_label AS gender,
       best_edu_label AS education, empl_stat_label AS employment,
       questionnaire, hh_outcome, ind_outcome
FROM person_profile WHERE pid=314585 ORDER BY wave;

-- Find every roster-listed household for that person, including non-resident membership.
SELECT wave, hhid, pid, r_pres_label AS residency, r_relhead_label AS relationship_to_head
FROM membership_profile WHERE pid=314585 ORDER BY wave,hhid;

-- Show everyone listed in the person's households in each wave. This preserves non-residents.
SELECT m.wave,m.hhid,m.pid,m.r_pres_label,m.r_relhead_label,m.r_gen_label,
       p.best_age_yrs,p.best_edu_label
FROM membership_profile m
JOIN (SELECT DISTINCT wave,hhid FROM household_membership WHERE pid=314585) target
  USING(wave,hhid)
LEFT JOIN person_profile p USING(wave,pid)
ORDER BY m.wave,m.hhid,m.pid;

-- Find residents sharing one household. Add no residency filter to include all listed members.
SELECT pid,r_relhead_label,r_gen_label FROM membership_profile
WHERE wave=4 AND hhid=407986 AND r_pres=1 ORDER BY pid;

-- Track household continuity through overlapping residents; all destinations are retained.
SELECT * FROM household_transitions WHERE from_wave=1 AND from_hhid=101012
ORDER BY shared_residents DESC;

-- Household income context along an individual's link-file household path.
-- Nominal monthly rand; fully imputed income. Check flags; this is not inflation-adjusted.
SELECT p.wave,p.pid,p.hhid,h.hhsizer,h.hhincome,h.hhincome_flg
FROM person_wave p LEFT JOIN household_wave h USING(wave,hhid)
WHERE pid=314585 ORDER BY wave;

-- Describe the sample, including attrition, rather than claiming population estimates.
SELECT wave,ind_outcome,count(*) AS sample_person_waves
FROM person_wave GROUP BY wave,ind_outcome ORDER BY wave,ind_outcome;

-- Search variable definitions and category codes before comparing a field across waves.
SELECT wave,module,source_variable,label,value_labels
FROM variable_dictionary
WHERE lower(label) LIKE '%income%' ORDER BY module,variable,wave;
