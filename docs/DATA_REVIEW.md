---
last_updated: 2026-11-12
---

# What the downloaded data supports

The consolidated database supports following individuals across waves and opening every household in which they are roster-listed. Household histories are networks of shared people, rather than permanent household entities.

## Coverage

All 92 selected files passed local size and Dropbox content-hash verification: 1,785,080,275 bytes. The main NIDS directories, wave folders and legacy cleaning archive were inspected. macOS resource forks, the old virtual environment, checkpoints, PNGs and generated graph directory were excluded.

| Wave | Release | People with wave evidence | Resident roster entries | Household snapshots | Successful individuals in link file |
|---|---|---:|---:|---:|---:|
| 1 | 6.1 | 31,141 | 28,226 | 7,296 | 26,776 |
| 2 | 3.1 | 35,216 | 34,085 | 9,127 | 28,538 |
| 3 | 2.1 | 42,736 | 37,397 | 10,219 | 32,597 |
| 4 | 1.1 | 52,764 | 42,337 | 11,895 | 37,396 |

Totals: 56,375 distinct people, 161,857 person-wave records, 38,537 household-wave snapshots, 158,990 roster memberships, and 32,100 adjacent-wave household overlap edges. Counts describe this downloaded sample. They are not weighted population estimates.

## Identity and membership

- `pid` follows a person. All five person questionnaire/derived modules are unique on `(wave,pid)`.
- Household membership is unique on `(wave,hhid,pid)`. There are 4,849 person-wave cases with more than one roster-listed household. Collapsing the roster to one row per person would lose information.
- No person is marked resident in multiple households in the same wave. Residency code 1 means resident across these four roster releases. Other codes include non-residency, death and special missingness; the wave-specific dictionary supplies exact labels.
- The latest downloaded link file has 50,379 people. The union includes another 5,996 people, principally roster-only records. Absence from the link file is explicit and does not discard the person.
- All roster household snapshots match the household questionnaire/derived tables. Every roster person-wave has a corresponding `person_wave` row.
- Positive link-file household IDs agree with administrative IDs wherever both are supplied. Canonical `person_wave.hhid` deliberately uses the link file; membership gives other roster associations.

An overlap edge means the same resident people appear in two household snapshots in consecutive waves. It is evidence of continuity, not proof that the household stayed at the same address. All edges are retained so splits and merges remain visible. Gaps in observation are not bridged by this adjacent-wave table; an individual's timeline can still show a later reappearance.

The official [NIDS data FAQs](https://saldru.uct.ac.za/nids/data-about-nids-faqs) confirm that NIDS follows individuals and that household IDs are wave-specific. They also describe derived mother/father PIDs and roster partner PIDs. Negative relationship values must be read as category codes, not linked as people.

## Variables and interpretation

The database contains all eight Stata modules for each wave: adult, child, proxy, admin, individual-derived, household-derived, household questionnaire and roster. Original module tables retain prefixes; consolidated modules replace the wave prefix with a `wave` column. A dictionary retains 8,180 wave-specific variable definitions, including the latest link file. CSV/SPSS alternatives remain preserved but do not compete as canonical inputs.

Useful individual fields include best age, gender, population group, education, employment, parent PIDs and income components. Household-derived fields include resident count, nominal monthly income, imputation flags and weights. Adult, child and proxy modules supply the detailed questionnaire domains.

Do not automatically average category codes or compare every similarly named variable across waves. Label wording, question coverage and some definitions change. For example, person 314585 is labelled Grade 1 in wave 1 and No Schooling in later waves; an explorer should show this recorded change rather than invent an educational regression story.

Keep missingness visible: system null, don't know, refusal, not applicable and missing are different. Positive sentinel codes also exist, such as 999 for dead/no data in some demographic labels and 3333/9999 in date variables. Generic `value >= 0` cleaning is insufficient. Raw codes remain untouched. No tagged Stata missing values were present in the imported dictionary metadata.

Fifteen wave-4 `best_gen` values are -9 without a label in that release's dictionary. Readable profiles show `Unlabelled code -9`, rather than silently treating these as system missing or inventing a label.

Summary pages should start with unweighted sample descriptions. Population estimates require an explicit cross-sectional or longitudinal weight choice, eligible denominator and survey design treatment. Income needs explicit imputation policy and a price basis before real-terms comparisons. The official [general FAQs](https://saldru.uct.ac.za/nids/general-faqs) describe the module structure and consistency limits.

## Older processed material

The original `NIDS_1_2_3_4.csv` contains 50,379 rows, 50,379 unique PIDs and 8,004 columns. Every parsed row has the expected width. It contains non-UTF-8 bytes on 605 physical lines. A byte-preserving Latin-1 read was used only to inspect structure; the source was not rewritten and Latin-1 is not asserted as the intended human-language encoding. Rebuilding from labelled Stata sources avoids depending on that export's text decoding and older merge choices.

The Refine archive contains 23,711 rows, 20 visible fields and 747 cleaning history entries, mainly occupation descriptions and industry classifications for wave 2. Its visible columns were exported without executing the history. Of its rows, 3,575 have non-numeric PIDs; 20,096 contain numeric PIDs found in the new person index. Matching numeric PIDs alone does not establish compatible household/release semantics. The extract stays separate until a release-specific crosswalk is verified.

`legacy/Nids_w3.csv` is a small aggregate inflation/spending table, not individual microdata. The trimmed CSVs are tiny old extracts and are not used to build the new consolidation.

## Remaining scope

No explorer is implemented yet. The proposal covers navigation and safe descriptive summaries. Full questionnaire harmonisation, inflation adjustment, survey inference, a verified legacy Refine crosswalk, and acquiring later survey waves remain separate work. Source downloads and identity checks do not establish those analyses.
