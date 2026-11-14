---
last_updated: 2026-11-13
---

# NIDS longitudinal workspace

## Open the explorer

The Next.js explorer opens at **http://127.0.0.1:3000** and uses the Python backend on port 8767. The survey database remains read-only.

```bash
cd ~/Development/nids
uv sync
npm --prefix frontend ci
npm --prefix frontend run build
```

Start the backend with `uv run python -m explorer --port 8767`, then run `npm --prefix frontend run start` in a second terminal. Use `npm --prefix frontend run dev` while editing the frontend.

See the Next.js section below for architecture and verification details.

Start with **Explore an example**, or press Ctrl/Cmd+K (or `/`) to search people, households, cohorts, views, concepts and variables. Person timelines cover all four waves. Household pages show residents, everyone roster-listed, and continuity links supported by shared residents. The overview has filterable descriptive charts, a sortable person list and matching CSV exports. The variable guide and source-field inspector show original definitions and raw values.

Person profiles group indicators into six domains: education, family/household, work, finances, health and housing. Numeric indicators show graphical same-wave percentile context; categories show response frequencies. Original source lists are available in a collapsed advanced section. ID lookup autocompletes after two digits.

Use **Follow this cohort** to freeze the overview's baseline selection and show those same people in all four waves, before and after the baseline. **Cohorts over time** shows person-dot trajectories, reference-wave colours that reveal mixing, missing/deceased states, person drill-down and full history export. Save a baseline selection under a name and reuse its fixed people across overview, histories, exports and comparison cards. Filters and searches update automatically without page reloads. Saved cohorts live separately in `data/cohorts.sqlite`. Example: http://127.0.0.1:8766/cohort?wave=1&employment=3.

See `docs/EXPLORER.md` for navigation, interpretation rules and verification.

Start with `data/derived/nids.duckdb`. It consolidates the downloaded waves 1–4, retains category labels and original source tables, and keeps household membership separate from individual observations.

**Person identity is `pid`. Household identity is `(wave, hhid)`.** Household IDs change between waves. Follow people across waves; follow household continuity through shared residents, allowing branches and merges. Never join households across waves on `hhid` alone.

## Files

```text
data/raw/
  dropbox/
    wave1/ ... wave4/           original Stata, SPSS and CSV releases
    NIDS_1_2_3_4.csv            original wide combined export, unchanged
    wave*_pids.csv             older identifier exports
    wave*_households           older membership lists
    *-trimmed.csv              small older extracts
    export.py, create_households.py, wave1.gv, wave1.gv.pdf
    legacy/
      fulldata-csv.google-refine.tar.gz
      Nids_w3.csv               small aggregate inflation table, not microdata
  download_metadata.json       Dropbox identities, sizes and expected content hashes
  expected_files.json          original discovery metadata for the main 91 files
  manifest.jsonl              verified local paths and hashes for all 92 files
data/derived/
  nids.duckdb                  canonical queryable consolidation
  *.parquet                   portable exports of the main tables
  variable_dictionary.csv     per-wave definitions and category code labels
  wave_summary.csv             coverage, not population estimates
  validation.json              counts, source inventory and linkage checks
  legacy_combined_review.json  structural review of the old wide CSV
  legacy/
    wave2_occupation_refine.csv  visible cleaned Refine extract, 23,711 rows
    refine_history.json         preserved cleaning history, not executed
docs/
  DATA_REVIEW.md               findings, identity rules and limitations
  explorer-proposal.html       rendered phase-two design proposal
  queries.sql                 working navigation examples
scripts/                      reproducible build, verification and legacy export
```

Original wave versions: W1 6.1, W2 3.1, W3 2.1, W4 1.1. These are the Dropbox releases downloaded here, not a claim that they are the latest releases. No wave 5 dataset was found in the inspected NIDS folders.

## Query the data

```bash
cd ~/Development/nids
uv sync
uv run python - <<'PY'
import duckdb
db = duckdb.connect('data/derived/nids.duckdb', read_only=True)
print(db.sql('''
  SELECT wave,pid,hhid,best_age_yrs,best_gen_label,best_edu_label
  FROM person_profile WHERE pid=314585 ORDER BY wave
''').df().to_string(index=False))
print(db.sql('''
  SELECT pid,r_pres_label,r_relhead_label
  FROM membership_profile WHERE wave=4 AND hhid=407986 ORDER BY pid
''').df().to_string(index=False))
PY
```

More examples are in `docs/queries.sql`: all of a person's roster households, everyone in those households, resident-only membership, income context and household continuity.

## Main tables

| Table | Grain | Purpose |
|---|---|---|
| `persons` | one row per `pid` | Index of everyone with source evidence |
| `person_wave` | one row per `(wave,pid)` | Link-file household and outcomes plus individual-derived variables; `is_resident` is true when the wave's roster lists the person as a resident |
| `person_profile` | same as `person_wave` | Adds wave-specific gender, population-group, education and employment labels. A table sorted by `(pid,wave)`, built from the label joins |
| `household_membership` | one row per `(wave,hhid,pid)` | Every roster entry, including non-residents and deceased statuses |
| `membership_profile` | same as membership | Adds residency, relationship-to-head and gender labels. A table sorted by `(wave,hhid,pid)` |
| `household_wave` | one row per `(wave,hhid)` | Household questionnaire plus derived income, size and weights |
| `household_transitions` | one resident-overlap edge between adjacent waves | Shared resident count and shares of origin and destination |
| `adult`, `child`, `proxy`, `admin`, `individual_derived` | one row per `(wave,pid)` | Full questionnaire modules; join on both keys |
| `variable_dictionary` | wave/module/variable definition | Original names, descriptions, category labels and tagged missing metadata |
| `link` | one row per `pid` | Latest downloaded link file, with household/outcome columns for all four waves |
| `source.*_w1` through `source.*_w4` | original source module | Original variable names and values |

The person-wave table includes roster-only people and attrition records; it is not limited to successful interviews. `hhid` is the positive household ID from the wave-4 link file, and can be null even when a roster household exists. Use membership tables to find **all** household associations. `has_link_record` and `has_admin_record` expose coverage.

The `w1_`…`w4_` prefixes are replaced by a `wave` column in consolidated modules. This is structural consolidation, not certification that all questionnaire variables are comparable across waves. Source codes, special missing codes and category definitions remain available. No missing or negative income codes have been silently converted to zero. Labels are resolved by wave.

## Rebuild and verify

```bash
cd ~/Development/nids
uv run python scripts/verify_downloads.py
uv run python scripts/build_dataset.py
uv run python scripts/export_refine.py
uv run python scripts/validate_dataset.py
```

To build a database beside the live one, check it, then swap it in with a rename, add `--database data/derived/nids.next.duckdb --no-exports`. The Parquet, CSV and `validation.json` files are then left untouched.

`verify_downloads.py` verifies file sizes and Dropbox's SHA-256-of-4-MiB-block-hashes. `build_dataset.py` rebuilds only derived artifacts and validates identity and membership keys. `validate_dataset.py` runs all documented SQL examples, decodes labels over every profile row, and checks person/household navigation. The download helper accepts fresh temporary Dropbox links as a JSON command argument; old links are single-use and are not saved.

The explorer implementation is in `explorer/`; `docs/explorer-proposal.html` remains the original design proposal. Run its real-dataset integration checks with `uv run python -m unittest discover -s tests -v`.


Household pages include a clickable family diagram for the selected wave and roster view: recorded mother/father links, marriages, cohabiting partners, and dotted relationships reported to the household head. Linked relatives outside the displayed roster are labelled separately. Relationship evidence and missing/status codes remain inspectable. Example: http://127.0.0.1:8766/households/4/401818. Construction/rendering lives in the `explorer/modules/kinship` module and uses the system Graphviz `dot` executable on PATH.


Use **Households across waves** on a person page or beside a household roster member to follow that same person's household associations through all four waves. Select a wave/household to see the corresponding family diagram with the followed person outlined. All roster and link-file associations remain separate, including non-resident entries and explicit missing waves. Example: http://127.0.0.1:8766/people/314585/households?wave=4.

Use **← / →** or the wave buttons to move through household snapshots. The chart stays in place, shared person cards move smoothly, and arrivals/departures fade with green/red outlines. **See what changed** lists the record and relationship differences. Missing waves remain explicit; household IDs can change without breaking the person-anchored story.

## Next.js frontend with the Python backend

The new React/TypeScript explorer runs at **http://127.0.0.1:3000**. Python continues to own DuckDB queries, household relationship rules, domain comparisons, cohort calculations and saved-cohort persistence. The existing Flask HTML interface remains available during migration.

Install and build once from this directory:

```bash
uv sync
npm --prefix frontend ci
npm --prefix frontend run build
```

Run the backend in one terminal:

```bash
uv run python -m explorer --port 8767
```

This starts four worker processes, so a page's concurrent requests are answered in parallel. Use `--workers N` to change the number, or `--workers 1` for a single process.

Run the frontend in another:

```bash
npm --prefix frontend run start
```

For frontend development, use `npm --prefix frontend run dev` instead. Both frontend commands bind to loopback on port 3000. Next.js proxies `/api/*` to Python on port 8767, so requests and saved-cohort cookies stay on the same browser origin. `NIDS_BACKEND_URL` can select a different Python address; rebuild the production frontend after changing it.

The Python page routes return typed JSON. The frontend validates incoming JSON with Zod and derives its TypeScript types from those schemas. CSV downloads use the same Python calculations through `/api/export.csv` and `/api/cohort.csv`.

Household history loads all four waves, every association and both residency views in one JSON response. Wave and residency changes then select local React state and update browser history. They make no further API request. Graphviz still calculates family layouts in Python; React renders the SVG elements and animates the cards. Survey files and the saved-cohort SQLite format are unchanged.

Checks:

```bash
uv run python -m unittest discover -s tests -v
npm --prefix frontend run typecheck
npm --prefix frontend run build
```

`scripts/verify_next_frontend.js` is a Playwright function for browser acceptance against the running frontend. It checks filters, profiles, household wave/residency navigation, missing and ambiguous associations, source inspection, cohorts, variables, exports, saved-cohort activation and mobile layout.

Survey metadata is fetched once from a content-versioned catalogue and reused from the browser cache. Source answers contain only a qualified variable ID and raw value; the client resolves question text, source files and category labels locally. Repeated source paths and codebooks are shared within the catalogue. Mutable cohort information uses a separate session revision, so changes in another tab invalidate it without redownloading survey definitions.

See [the endpoint protocol audit](docs/PROTOCOL_AUDIT.md) for the complete route inventory, measured before/after payloads and cache behavior. Reproduce current response measurements with:

```bash
uv run python scripts/audit_payloads.py --origin http://127.0.0.1:8767 --output /tmp/nids-payloads.json
```

`scripts/verify_protocol_cache.js` is the browser-runner check for exact source-value reconstruction, catalogue reuse, compressed transfer and reload caching. Its golden source-value digest comes independently from `Dataset.fields(3, 720561, Module.ADULT)` and must be regenerated if the underlying survey release changes. Restart the backend after rebuilding survey data so the catalogue receives its new content version.
