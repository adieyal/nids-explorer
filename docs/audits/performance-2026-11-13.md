---
date: 2026-11-13
branch: audit-performance
base: main @ de983bd
scope: read-only audit; no production code changed
---

# Performance audit, 2026-11-13

## Summary

The site feels sluggish for three separate reasons. None of them is "the codebook is sent with every request".

1. **The legacy pages fetch after hydration, in four sequential stages.** Document, then JS, then `/api/<page>`, then `/api/metadata/<v>` and `/api/session`, then (overview only) six `/api/distribution` calls. Seven of the nine pages still work this way. The two server-first routes (`/concepts`, `/concepts/[key]`) are usable at 164 ms and 226 ms; the client-fetched routes take 370 to 1,590 ms. Over a Slow 4G profile the gap is 3.1 s against 0.19 s.
2. **A few endpoints are slow on the server for avoidable reasons.** `person households` takes 1.1 to 1.4 s (3.9 s for the ambiguous case), because 8 to 9 Graphviz subprocesses run per request and their SVG output is only parsed back for geometry. `cohort` ships and rebuilds 603 KB of trajectories on every page, sort or state click. `overview` computes five chart queries whose result the frontend discards. Person and household pages issue 26 to 92 SQL statements, mostly repeated label lookups and a per-person existence check.
3. **First-load cost.** On a cold browser the 1.9 MB metadata catalogue costs 217,795 B (gzip). That is 66 to 99% of all API bytes on the seven client-fetched routes (66% only for the 603 KB cohort page), including `/saved-cohorts`, which uses none of it.

**Your belief, checked against numbers.** *Refuted for requests, partly true for first load.*

- No page payload contains codebooks, variable definitions or concept definitions. The static parts that do repeat per response are small: `domain_tabs` 826 B, `domain_indicators` 755 B and `indicator_cards` 1,263 B on every person page (about 2.8 KB raw), and `summary.charts` 3.6 KB on every overview response.
- The catalogue is fetched once per version. It is `immutable`, `max-age=31536000` and has an ETag; a conditional request returns an empty 304. On a warm browser it costs 0 bytes and about 10 ms. The Next server fetches only the 162 B manifest per request.
- What is true: every legacy page waits for the catalogue (`lib/protocol.ts:443`) even when it needs no definitions, so a cold profile pays 217 KB before the first useful pixel. Client parse cost is small: `JSON.parse` 13 ms, zod roughly 40 ms.
- The catalogue is 1,911,402 B raw, not 2.5 MB. 89% of it (1,708,289 B) is the 8,180 variable definitions; the 20 curated concepts are 18 KB.

**What changed since the previous protocol audit** (`docs/PROTOCOL_AUDIT.md`, `docs/protocol-payloads.json`). Re-running `scripts/audit_payloads.py` against the same 15 paths:

| Sample | Audit "after" | Now |
|---|---:|---:|
| overview | 11,467 | 12,154 (+6%) |
| person_source | 8,234 | 9,851 (+20%, domain cards and indicator cards) |
| person_adult | 48,570 | 50,187 (+3%) |
| the other 12 | — | unchanged, byte for byte |

The catalogue grew from 1,893,134 to 1,911,402 B raw (+1%), and gzip transport is now 217,420 B (it was 215,261). The audit's conclusion still holds: the payloads are already compact. **That audit measured bytes, not time.** It never measured server time, the request waterfall or time to usable content, which is where the problem is. Two of its claims need qualifying: "Wave/residency changes still make zero network requests" is still true, but every page, sort, follow-wave and state change refetches the whole page; and "reloading transferred zero catalogue bytes" is true for warm browsers only.

## Ranked findings

Gains are estimates, derived from the measurements in the detail section. "Size" is S (under 5 files), M (5 to 12), L (up to 20 production files).

| # | Area | Measurement | Cause | Proposed fix | Estimated gain | Size |
|---|---|---|---|---|---|---|
| 1 | Frontend waterfall | Usable at 1280 px: overview 606 to 687 ms, person 501 ms, person-households 1,588 ms, saved-cohorts 369 ms; server-first `/concepts` 164 ms. Nothing is fetched until JS has run (first `/api` call starts at 314 to 357 ms) | `frontend/components/explorer.tsx:61` fetches in `useEffect`; `"use client"` in `app/cohort`, `app/variables`, `app/saved-cohorts`, `app/people/[pid]/households`, `app/households/[wave]/[hhid]/page.tsx` (exempted at `eslint.config.mjs:67`); overview and person use client wrappers (`components/overview.tsx:29`, `components/person.tsx:13`) | Server Component pages: one server `loadPage` that fetches the page JSON, the session and, for overview, the charts in parallel; client leaves for interaction only | 250 to 400 ms per page on localhost; about 1.5 s cold and 0.5 s warm on 4G (3.1 s to about 0.4 s on Slow 4G) | L |
| 2 | Catalogue to browser | 217,795 B gzip on first visit; 66 to 99% of API bytes on the 7 client-fetched routes; `/saved-cohorts` needs 0 definitions | `lib/protocol.ts:443` awaits `metadataFor()` for every page; `lib/protocol.ts:198` loads all 8,180 variables | Resolve variable definitions on the server (it already holds the catalogue via `lib/backend.ts:79`) and ship only the ids a page uses; drop the client catalogue and the client zod validation | −217 KB gzip on every cold load; −36 KB gzip zod chunk; −60 to 70 ms client CPU. A heavy page (adult module, about 1,400 fields) adds roughly 35 KB gzip of definitions | M (after #1) |
| 3 | Backend: person households | 1.1 to 1.4 s (4 concurrent: 1.35 to 1.40 s each); ambiguous case `/people/316891/households?wave=1` 3.9 s; household page 210 to 300 ms | `explorer/family.py:284` runs `dot` once per snapshot: 9 calls from `explorer/app.py:611,620`, 8 of them measured at 1.07 s. About 55 ms of each is process start. The SVG is built and re-parsed only to get geometry (`explorer/layout.py`, `protocol.py:311`) | Memoise `(FamilyGraph, layout)` per `(wave, hhid, residents_only)` in process (data is fixed; focus pid and URLs do not change geometry). Skip the SVG round trip for geometry | Warm: 1.3 s to about 0.3 s. First visit to a person is still about 1.0 s unless layouts are precomputed or `dot` calls are batched | M |
| 4 | Cohort page payload | 603,010 B raw, 112,568 B gzip; 98% is `trajectory_data` (591,680 B). `page=2` re-sends 602,930 B. Server 235 to 317 ms warm, no SQL. Cold first request 1.4 s. Client: 372 ms CPU in the trajectories chunk | `explorer/app.py:479-482` builds and serialises every person's states on each request; trajectories depend only on the baseline, not on `page`, `follow_wave` or `state`. `explorer/cohorts.py:125` builds 124k Python objects (114k `status()` calls) on a cold cache; `lru_cache(maxsize=4)` at `app.py:455` | Serve trajectories as a separate resource keyed by baseline, packed (one char per state), with `ETag` and `max-age`; page data only carries the 40 records. Replace the per-row Python loop in `cohort_history` with SQL aggregates | Each page, follow or state click: −110 KB gzip and −250 ms server, no client trajectory rebuild. First load of a big baseline: −1.0 s cold | M |
| 5 | Overview server time | 98 ms (164 ms with `f=` filters). 10 to 12 SQL statements, 65 ms in DuckDB | `Dataset.summary` (`explorer/data.py:530`) builds six charts (`summary.charts`, 3.6 KB on the wire) that the frontend schema drops (`frontend/lib/api.ts:299`); the `/distribution` calls already cover those charts | Reduce `summary` to the four counts the page uses; remove the correlated `EXISTS` (24 ms to 4.5 ms measured) by precomputing a resident flag | 98 ms to about 35 ms | S |
| 6 | Predicate re-evaluation | One `matching_people` costs 14 to 57 ms (1 to 3 filters). Overview with `f=` plus 6 charts runs it 7 times, 244 ms of identical work | `explorer/app.py:145,329` call `rules.matching_people` per request; `persistence/duckdb/rules/matching.py:48` has no cache | Per-process LRU on `(predicate, wave)` in the rules use case (data is read-only) | 244 ms to about 35 ms CPU on a filtered overview; shortens the chart fan-out | S |
| 7 | Person page | 190 to 390 ms for 12 to 67 KB. 35 SQL statements; 12 to 36 label lookups at about 1.5 ms; `person_profile` read four times (13 ms each) | `Dataset.labels` (`data.py:362`) caches per request only; `history` (`data.py:422`) runs one query per wave; `fields` (`data.py:512`) re-runs `variables()` and `json.loads` of the codebook for up to 2,000 variables, then `field_values` (`protocol.py:189`) sends only the raw value | Process-wide label cache; one history query; stop computing display labels the wire does not carry | 60 to 150 ms (adult module 390 ms to about 240 ms) | S–M |
| 8 | Household N+1 | `SELECT 1 FROM persons WHERE pid=?` ran 16 times (19 ms) for a small household and 73 times (93.5 ms of 363 ms) for a 50-person one | `Dataset.relationship` (`data.py:387`) | Process-wide set of person ids (56,375 ints) | 20 to 90 ms per household page | S |
| 9 | DuckDB layout | `person_profile` and `membership_profile` are views with 4 and 3 `variable_dictionary` joins plus `json_extract_string` per row. Materialised: single-person history 13.3 to 3.8 ms; household members 10.2 to 5.8 ms; cohort query 310 to 226 ms. ART indexes did not help (3.8 to 5.2 ms; persons lookup 1.16 to 0.95 ms) | `scripts/build_dataset.py:145,149` define the views | Build them as tables, sorted by `(pid, wave)` and `(wave, hhid, pid)`; add no indexes | 15 to 30% of DuckDB time on person, household and cohort pages | S–M |
| 10 | Cold start | After a restart: cohort 1.4 s, `concepts/search` 0.4 s (1.3 s under load), `create_app` 636 ms. The search cost is `raw_variables.observed` (45 queries, 165 ms) building automatic concepts lazily | `explorer/persistence/duckdb/concepts/raw_variables.py:30`; `saved_history` is built on first request | Warm the concept search and the default cohort baseline in `create_app` | First request after restart: −0.2 to −1.3 s | S |
| 11 | Overview fan-out | 6 chart requests start only after the page JSON and catalogue arrive (about 624 ms), then run in parallel (45 to 85 ms each) | `features/charts/components/ChartCard.tsx:44` fetches per card in the browser | Covered by #1: fetch charts server-side in parallel with the page | included in #1 | — |
| 12 | HTTP caching | Every JSON response except the catalogue is `no-store`, including fixed `/concepts/<key>`, `/concepts/search`, `/domains` (11 ms, 1.4 ms, 2.8 ms) | `explorer/app.py:171-175` `after_request` | After #1 these are server-fetched; add `max-age` only if browser fetches remain | negligible today | S |

**Checked and not a problem:**

- DuckDB connection setup per request costs 0.06 ms, because the survey connection stays open and DuckDB shares the instance.
- Temp tables for scoped cohorts cost 2.3 ms for 2,220 ids and 15 ms for 30,000.
- Flask does not compress, but the Next `/api` proxy does (cohort wire size 112,761 B) and the Next-to-Flask hop is loopback. The proxy adds 1.5 to 2.6 ms.
- The 112 KB polyfill chunk is `noModule`; modern browsers do not fetch it.
- First-load JS is about 196 KB gzip on the wire (12 chunks) and nearly identical on every route: react-dom 72 KB, Next client 46 KB, zod 36 KB, app code about 40 KB. No route-specific bundle problem.
- `GET /` is not slow because of JSON: serialisation is 1 to 2 ms. The cohort page is the only endpoint where serialisation matters (166 ms for 603 KB).

## Work packages

Packages touch disjoint files except where noted. Each is at most 20 production files. WP1 fixes the contract (see below) so WP2 to WP5 run in parallel against a stub.

| WP | Content | Findings | Production files (approx.) | Depends on | Size |
|---|---|---|---|---|---|
| **WP-A** Backend hot paths | Drop dead overview charts; per-process caches for labels, person ids and `matching_people`; one-query history; stop building display labels in `fields`; warm-up in `create_app` | 5, 6, 7, 8, 10 | `explorer/data.py`, `explorer/protocol.py`, `explorer/app.py` (overview, person, create_app only), `explorer/modules/rules/application/use_cases.py` + facade: 5 to 7 | — | M |
| **WP-B** Family layout cache | Memoise graph and layout per `(wave, hhid, residents)`; remove the SVG round trip for geometry | 3 | `explorer/family.py`, `explorer/layout.py`, `explorer/protocol.py` (story_snapshots only), `explorer/app.py` (person_households, household only): 4 | — | M |
| **WP-C** DuckDB layout | Materialise `person_profile` and `membership_profile`; add a resident flag to `person_wave`; rebuild script and hash check | 9 (and the EXISTS part of 5) | `scripts/build_dataset.py`, `explorer/data.py` (queries only), `docs/` note: 2 to 4 | Rebuild of `data/derived/nids.duckdb` | S |
| **WP-D** Cohort trajectories resource | New packed trajectories endpoint keyed by baseline, with ETag; `cohort` returns only page records; SQL aggregates replace the row loop; client trajectories read the resource | 4 | `explorer/app.py` (cohort), `explorer/cohorts.py`, `explorer/protocol.py` (cohort wire), `frontend/components/cohort.tsx`, `trajectories.tsx`, `frontend/lib/api.ts`/`protocol.ts` (cohort schema): 8 to 10 | WP1 contract if done after it | M |
| **WP1** Server page loader (foundation) | `loadPage(page, searchParams)` in `frontend/lib`: fetches the page JSON and session in parallel, resolves definitions server-side, validates with zod on the server only | 1, 2 | `frontend/lib/backend.ts`, `lib/protocol.ts`, `lib/api.ts`, new `lib/page.ts`, `app/layout.tsx`: 5 | — | M |
| **WP2** Simple pages server-first | `/saved-cohorts`, `/variables`, `/households/[wave]/[hhid]`, `/people/[pid]/households` as Server Components; remove from the `eslint` exemption list | 1, 2 | 4 page files, `components/variables.tsx`, `households.tsx`, `family.tsx`, `eslint.config.mjs`: 8 to 10 | WP1 | M |
| **WP3** Person page server-first | `/people/[pid]` as a Server Component; client leaves only for the domain editor and field search | 1, 2 | `app/people/[pid]/page.tsx`, `components/person.tsx`, `components/ui.tsx` (split server and client parts): 3 to 5 | WP1 | M |
| **WP4** Overview server-first | Overview and its six charts fetched in parallel on the server; `ChartCard` receives data as props and refetches only on edit | 1, 11 | `app/page.tsx`, `components/overview.tsx`, `features/charts/*`: 6 to 8 | WP1 | M |
| **WP5** Retire client catalogue | After WP2 to WP4 land: delete the browser catalogue loader, `explorer.tsx`, and the client zod bundle | 2 | `components/explorer.tsx`, `lib/protocol.ts`, `features/shell/*`: 4 to 6 | WP2, WP3, WP4 | S |

**Contract to fix before dispatching WP2 to WP4** (per the "Settle the design before building" rule, this needs your agreement first):

- `loadPage<K>(page: K, search: URLSearchParams, cookie: string): Promise<View<K>>` returns the same `View<K>` the components consume today, hydrated on the server.
- Pages receive their data as props. `ExplorerPage`'s `refresh` becomes a Server Action that revalidates the route.
- The shell reads `meta` (saved cohorts, active cohort) from the same loader, not from a client publish.

**Decided (2026-11-13):**

- The contract above is accepted, together with `docs/audits/design-2026-11-13.md` §3.6: pages await the main view and call `notFound()`; secondary data streams in in-page `<Suspense>` with `Skeleton`; no segment `loading.tsx` above routes that can 404; navigation uses `router.push` in `startTransition`. WP1–WP5 here replace the design audit's WP5. The `cookie` argument stays until phase 4 P4-8 replaces it with the `cohort=` scope.
- **WP-D is dropped.** Phase 3 replaces the cohort payload with path counts and a paged people endpoint.
- **WP-C** builds the new database to a separate file, checks it, then swaps it in with an atomic rename; the running app keeps its open file until the user restarts it.
- Order on shared files: WP-A before WP-B; WP3 (person) before phase 3 PR G; WP4 (overview, charts) before the design audit's WP6 and WP7.

**Follow-ups after WP1–WP5 landed (2026-11-13):**

- The browser still ships about 36 KB gzip of Zod schemas. Client components import `href` from `lib/api.ts`, and concept search, lookup, the domain list and the cohort mutations still validate in the browser. Remove it as its own package (about 25 files): move page schemas to server-only `lib/protocol.ts` and turn those fetches into Server Actions. Do it after phase 4 P4-8, which rewrites the cohort mutations.
- `/cohort` now carries its expanded trajectories in the RSC payload (159 KB gzip). Phase 3 PR F1 replaces it with path counts.
- `.loading-line` and `.fetch-status` in `globals.css` are dead; the design Wave B packages delete them with their page's CSS.

**Suggested order.** WP-A, WP-B, WP-C and WP-D need no frontend contract and can start now, in separate worktrees (WP-A and WP-B both touch `explorer/app.py` and `explorer/protocol.py`, in different functions; merge WP-A first). WP1 can run in parallel with all four. WP2 to WP4 run in parallel after WP1. WP5 closes.

**Biggest win per effort:** WP-A (overview 98 to 35 ms, filtered fan-out 244 to 35 ms, person pages 60 to 150 ms faster) and WP-B (person households 1.3 s to 0.3 s warm) are the cheapest. WP1 plus WP2 to WP4 is the largest in absolute terms: they remove the waterfall and the 217 KB cold download.

## Detail

### Method and caveats

- Servers: Flask on 8778 (`uv run python -m explorer --port 8778`) against a copy of `data/cohorts.sqlite` in the worktree and the real read-only `nids.duckdb` (symlinked, never written). Next on 3078 (`next build`, then `next start`, `NIDS_BACKEND_URL=http://127.0.0.1:8778`). Both stopped when done. Ports 3000, 8766, 8767 and 8779 were not touched.
- Scratch scripts and the DuckDB copy used for experiments live in `/tmp/audit/`, outside the repo.
- The machine was shared with other agents during measurement: load average 4 to 12 on 14 cores. Warm medians were taken twice; the table below shows the second, quieter run, with the first in parentheses where they differ by more than 20%. Treat absolute numbers as ±25%; the ratios are stable.
- "Cold" means the first request after a fresh Flask start. It includes first-touch work (DuckDB page cache, lazily built concepts, the first `cohort_history`).
- Browser timing: Playwright, Chromium, viewport 1280×800, localhost, no throttling unless stated. "Usable" is the first moment `main` has an `h1` and `aria-busy` is not `true`, which for the legacy pages means the data has rendered. Cold is a fresh context; warm is a second context navigation in the same context with the HTTP cache primed.

### 1. API endpoints

Server time is the median of 5 warm runs; cold is the first run after restart. Raw and gzip are body bytes (gzip level 6, computed locally; Flask only compresses the catalogue itself). Every row except the catalogue and manifest has `Cache-Control: no-store` and no ETag.

| Endpoint | Raw B | Gzip B | Cold ms | Warm median ms |
|---|---:|---:|---:|---:|
| overview | 12,009 | 1,942 | 112 | 98 (88) |
| overview, `f=` age, gender, employment | 12,485 | 1,755 | 163 | 164 (158) |
| overview, sort=income, page 3 | 12,325 | 2,070 | 121 | 93 |
| cohort, wave 1 baseline | 603,010 | 112,568 | 1,396 | 317 (270) |
| cohort, `f=` filtered (2,220 people) | 52,750 | 11,387 | 236 | 21 |
| cohort, saved cohort | 52,786 | 11,439 | 282 | 21 |
| person, individual_derived | 12,212 | 2,120 | 175 | 234 (185) |
| person, adult module | 67,315 | 6,183 | 308 | 388 (279) |
| person, roster | 6,087 | 1,680 | 197 | 191 |
| person households (wave 1) | 11,150 | 1,597 | 1,298 | 1,328 (1,350) |
| person households (wave 4, residents) | 11,150 | 1,599 | 1,565 | 1,318 (1,664) |
| person households, ambiguous (316891) | 140,882 | 14,549 | — | 3,869 (single run) |
| household, 50 members | 7,755 | 1,513 | 419 | 300 (348) |
| household, wave 1 | 12,315 | 2,212 | 331 | 212 (284) |
| variables, no query | 1,988 | 576 | 15 | 11 |
| variables `q=income` | 1,904 | 561 | 22 | 15 |
| variables `q=education`, wave 3, adult | 1,208 | 448 | 15 | 11 |
| saved-cohorts | 399 | 257 | 4 | 2 |
| concepts/search `q=inc` | 3,313 | 655 | 398 | 8 |
| concepts/search, empty, limit 100 | 15,583 | 1,738 | 1,303 | 11 |
| concepts/`age` | 575 | 266 | 3 | 1.4 |
| concepts/`household_income` | 649 | 299 | 2 | 1.5 |
| coverage `age` | 312 | 143 | 36 | 25 |
| coverage `employment_status` | 732 | 263 | 55 | 35 |
| distribution `age` | 1,138 | 429 | 24 | 14 |
| distribution `age` with 2 filters | 1,216 | 349 | 118 | 59 |
| distribution `gender` | 328 | 221 | 26 | 16 |
| distribution `employment_status` | 740 | 331 | 28 | 18 |
| distribution `interview_outcome` | 1,337 | 526 | 41 | 19 |
| distribution `household_residents` | 892 | 331 | 20 | 11 |
| distribution `household_income` | 995 | 364 | 56 | 34 |
| crosstab employment × gender | 1,390 | 472 | 39 | 32 |
| crosstab age × income, 2 filters | 4,906 | 697 | 209 | 131 |
| domains | 827 | 338 | 4 | 2.8 |
| lookup/suggestions | 728 | 154 | 36 | 21 |
| search/suggestions | 288 | 157 | 29 | 18 |
| metadata manifest | 162 | 111 | 3 | 1.6 (`no-cache`) |
| session | 419 | 292 | 3 | 2.6 |
| health | 39 | 58 | 5 | 3.4 |
| **metadata/`<sha>`** | **1,911,402** | **217,420 on the wire** (225,530 at level 6 locally) | 6 | 4 (`public, max-age=31536000, immutable`, weak ETag; conditional request: 304, 0 B) |
| export.csv wave 4 | 5,064,495 | — | 2,046 | streamed, `no-store` |
| cohort.csv, wave 1, 20 to 30 | 1,532,393 | — | 656 | streamed, `no-store` |

**What repeats and is static.** Measured by key, top level and one level down:

| Endpoint | Static or repeated part | Bytes |
|---|---|---:|
| every person page | `domain_tabs` (domain list, also at `/domains`) | 826 |
| every person page | `domain_indicators` | 755 |
| every person page | `indicator_cards` (labels and categories repeat per concept; the values are data) | 1,263 |
| every overview | `summary.charts` (unused by the frontend) | 3,578 |
| every cohort page | `trajectory_data` (depends on baseline only) | 591,709 |
| any page | codebooks, variable definitions, concept definitions | 0 |

The rest of each payload is record data: person `fields` (62,106 B for the adult module are the person's own raw answers), overview `people` (7,852 B), household `family_tables` and `layout`. In the catalogue: `variables` 1,708,289 B (196 KB gzip), `codebooks` 176,530 B (25.6 KB gzip, 581 shared), `concepts` 18,197 B, everything else under 4 KB.

### 2. Server time breakdown

Method: an in-process Flask test client with a proxy around the DuckDB connection (counts statements, times `execute` and `fetch`), plus `cProfile`. `other` is wall time minus DuckDB.

| Endpoint | Wall ms | DuckDB ms | Statements | Other (Python) ms | Where it goes |
|---|---:|---:|---:|---:|---|
| overview | 69 to 108 | 65 to 102 | 10 | 4 | totals 22 to 35 ms (correlated `EXISTS`), household buckets 10 to 18 ms, people page 8 to 11 ms; chart queries discarded by the frontend |
| overview with `f=` | 108 to 168 | 95 to 103 | 12 | 4 to 72 | the same plus `matching_people` 14 to 57 ms |
| cohort wave 1 (cached history) | 235 to 337 | 2 | 1 | 233 to 335 | `trajectories()` 148 ms self plus genexpr 115 ms plus JSON 166 ms (cProfile numbers, inflated) |
| cohort wave 1 (cold) | 1,396 (3,666 under cProfile) | 2 | 1 | rest | `cohort_history` loop over 124k rows: 114k `status()` and `outcome_labels()` calls (1.2 s cProfile) |
| person, derived | 140 to 234 | 123 to 129 | 26 to 35 | 18 to 105 | `person_profile` view 4× at 13 to 17 ms, 12 label lookups, 3 `position` calls at 33 ms |
| person, adult | 212 to 388 | 182 to 216 | 26 to 35 | 30 to 95 | the wide `SELECT` of about 1,400 columns 78 ms; `fields` 64 to 88 ms self (JSON parse of codebooks the wire drops) |
| person households | 1,250 to 1,375 | 168 to 233 | 54 | **1,083 to 1,142** | `family_svg` 8 calls = 1.07 s (about 138 ms each, of which about 55 ms is process start); 36 label lookups 71 ms |
| household (small) | 212 to 259 | 84 to 89 | 33 | 128 to 156 | `family_svg` 163 ms; 16 `persons` lookups |
| household (50 members) | 294 to 363 | 156 to 204 | 92 | 138 to 159 | **73 `persons` lookups = 93.5 ms** |
| variables | 8 to 13 | 6 to 10 | 2 | 2 | `ILIKE` on `value_labels` JSON; fine |
| distribution, no filter | 12 to 25 | 8 to 11 | 1 | 1 to 16 | one SQL statement |
| distribution, 2 filters | 69 to 82 | 66 | 2 | 5 | predicate 31 ms plus counts 31 ms |
| crosstab, 2 filters | 134 to 165 | 86 | 2 | 48 | predicate 32 ms plus counts 45 ms, Python 48 ms |
| coverage | 37 to 53 | 37 | 4 | 2 | four identical-shape queries |

Findings from this table:

- **Serialisation matters in one place.** JSON encoding is 1 to 3 ms everywhere except `cohort` (166 to 185 ms for 603 KB, because the dataclass tree goes through `app.json`).
- **N+1 and repeated queries:** 12 to 36 identical `SELECT value_labels FROM variable_dictionary` per page (cached only inside one `Dataset`), 4 `person_profile` queries per person, 16 to 73 `persons` existence checks per household. All are fixed data.
- **No per-request connection cost.** `duckdb.connect` takes 0.06 ms while the survey connection is open (54 ms when alone, which does not occur here).
- **Concurrency is fine.** The overview fan-out (page plus 6 charts) takes 101 ms concurrent against 181 ms sequential; four concurrent person-households requests each take about 1.38 s.
- **Per-process caches that exist:** `saved_history` (`lru_cache`, 4 entries), the concept catalogue, automatic concepts after first use, the metadata blob. **Missing:** labels, person ids, matched people, family layouts, trajectories.

### 3. Frontend

**First-load JS per route.** `next build` (Turbopack) prints no per-route sizes, so these come from the scripts in each route's HTML and the measured transfer. All ten routes are dynamic (`ƒ`, `force-dynamic` in `app/layout.tsx:13`).

| Route | JS chunks | JS on the wire (gzip) | Total API bytes, cold | Of which catalogue |
|---|---:|---:|---:|---:|
| `/` | 11 | 195,575 | 225,988 | 217,795 |
| `/cohort` | 11 | 196,153 | 331,197 | 217,795 |
| `/people/[pid]` | 12 | 197,821 | 220,826 | 217,795 |
| `/people/[pid]/households` | 12 | 198,581 | 220,311 | 217,795 |
| `/households/[w]/[id]` | 12 | 198,524 | 220,927 | 217,795 |
| `/variables` | 11 | 196,273 | 219,775 | 217,795 |
| `/saved-cohorts` | 10 | 192,517 | 219,057 | 217,795 |
| `/concepts` | 10 | 185,809 | 0 | 0 |
| `/concepts/[key]` | 10 | 185,809 | 0 | 0 |

Largest chunks (raw/gzip): react-dom 229 KB/72 KB, Next client 169 KB/46 KB, zod 126 KB/36 KB, a 113 KB polyfill (`noModule`, not fetched), the largest app chunk 38 KB/12 KB. The HTML shells are 8.7 to 16 KB (2.8 to 4.4 KB gzip); `/concepts` is 40 KB because its list is server-rendered. The catalogue does not reach the browser through the HTML.

**Waterfall, cold, `/?wave=4`** (ms from navigation start):

```
0     HTML shell (4.8 KB)
~120  first paint ("Loading this view…")
357   /api?wave=4                      → 484   (page JSON)
492   /api/metadata/<v>  217,795 B     → 514   starts only after the page JSON gives the version
492   /api/session
624   6× /api/distribution             → 712   starts only after the page is hydrated
723   charts done · ~1,219 idle
```

Warm browser: the same waterfall minus the catalogue bytes (0 B, about 10 ms), so usable time barely moves (606 vs 687 ms). The catalogue is not what is slow on localhost; the sequencing is.

**Time to usable at 1280 px** (Playwright, ms):

| Page | Cold | Warm | FCP | Notes |
|---|---:|---:|---:|---|
| overview | 687 (charts 723) | 606 (651) | 120 | 21 requests cold |
| overview, filters and 3 charts | 465 (542) | 496 (582) | 84 | |
| cohort, wave 1 | 1,072 | 914 | 76 | 372 ms client CPU in the trajectories chunk |
| cohort, filtered | 496 | 568 | 76 | |
| person | 501 | 545 | 84 | |
| person, adult | 585 | 579 | 76 | |
| person households | 1,588 | 1,811 | 76 | backend-bound |
| household | 751 | 799 | 88 | |
| variables | 499 | 442 | 92 | also fires `/api/search/suggestions` on load |
| saved-cohorts | 369 | 395 | 80 | 219 KB of API for 399 B of data |
| concepts (server-first) | 164 | 168 | 116 | usable at first byte |
| concept detail | 226 | 221 | 148 | |

Network-throttled (CDP), usable time, cold and warm:

| Page | 4G (9 Mbps, 170 ms RTT) | Slow 4G (1.6 Mbps, 150 ms RTT) |
|---|---|---|
| overview | 1,552 / 912 | 3,347 / 783 |
| person | 1,628 / 785 | 3,149 / 698 |
| saved-cohorts | 1,349 / 739 | 3,084 / 682 |
| concepts (server-first) | 232 / 328 | 189 / 292 |

The server-first page is already usable when the HTML arrives, so throttling does not change it. The client-fetched pages pay one round trip per stage and, on a cold profile, the 217 KB catalogue.

**Client CPU (Chrome profiler, cold load, excluding idle):** person 307 ms, person adult 381 ms, overview 322 ms, `/concepts` 162 ms (floor), cohort 854 ms. The catalogue itself costs `JSON.parse` 13 ms and zod about 40 ms. Cohort's extra 370 ms is the trajectories code.

**Client components that should be server components:** all five legacy page files are `"use client"` and hand-listed as exemptions in `eslint.config.mjs:67`; `components/ui.tsx:1` marks the whole file client, although `Heading` and `Stats` use no hooks (`QueryLink`, `Pagination`, `SearchInput`, `QueryForm`, `SourceFields` and `SaveCohort` do); `components/overview.tsx`, `person.tsx`, `cohort.tsx`, `households.tsx`, `variables.tsx` are client trees because they sit under `ExplorerPage`. `features/charts/components/ChartGrid.tsx` and `ChartCard.tsx` fetch in the browser (`features/charts/api.ts`). `app/saved-cohorts/page.tsx` is a pure list and needs no client code at all.

### 4. The DuckDB file

`data/derived/nids.duckdb`: 173.7 MiB, 18 tables in `main` (plus 64 in `source`), two views, no indexes or constraints.

- **Views.** `person_profile` (4 `variable_dictionary` joins, `json_extract_string` per row) and `membership_profile` (3 joins) are what `history`, `people`, `members` and `cohort_history` read. `EXPLAIN ANALYZE` of a single-person lookup: 32 ms wall including four joins against `variable_dictionary`.
- **Materialise.** Measured in a scratch copy (`/tmp/audit/scratch.duckdb`): `person_profile` as a table sorted by `(pid, wave)`: single-person history 13.3 to 3.8 ms (3.5×); the cohort baseline query (31k people × 4 waves) 310 to 226 ms; `membership_profile` sorted by `(wave, hhid, pid)`: household members 10.2 to 5.8 ms.
- **Indexes do not help.** An ART index on `person_profile_mat(pid)`: 3.8 to 5.2 ms. On `persons(pid)`: 1.16 to 0.95 ms. Row counts are 56k to 162k; scans are already fast. The fix for the 73 existence checks is not an index but not issuing them.
- **Overview totals.** The correlated `EXISTS` over `household_membership` costs 24 ms; the same totals without it 4.5 ms. A precomputed "resident in this wave" column in `person_wave` removes it.
- **Not worth it.** Precomputed chart tables: the distribution queries are 8 to 11 ms unfiltered; the cost is in filtered cases (31 ms predicate, repeated), which a per-process cache covers. `variable_dictionary` search (`ILIKE` over the JSON labels) takes 3 to 6 ms.

### 5. What I could not measure

- **Absolute timings on a quiet machine.** Load stayed at 4 to 12 during the run. Ratios and statement counts are reliable; milliseconds are ±25%.
- **Real-network behaviour beyond CDP throttling.** No real device or WAN; the throttled numbers are emulated.
- **`next build` per-route first-load JS.** Turbopack prints none; derived from the HTML scripts instead.
- **Memory.** Not measured: the effect of the proposed in-process caches on resident size (labels, 56k ids and layouts are small; cached trajectories per baseline are not).
- **Full cold start of Next.** The first request after `next start` also builds the server-side catalogue; only the warm TTFB (7 to 15 ms, 54 ms for `/concepts/[key]`) was measured.
- **Saved cohorts beyond one.** The store copy holds one cohort (2,220 members); scoped-cohort cost for a large saved cohort was only extrapolated from the 30,000-id temp table (15 ms).
