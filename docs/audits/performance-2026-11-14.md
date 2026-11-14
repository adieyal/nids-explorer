---
date: 2026-11-14
branch: perf-page-latency
base: main @ 9243668
scope: page latency in production mode; measure first, then fix
---

# Page latency audit, 2026-11-14

## Method

- Isolated copy: Flask on 8795 (`create_app(<empty temp store>, warm=True)`) over the read-only `nids.duckdb` (symlinked); Next 16 production build, `next start` on 3105 with `NIDS_BACKEND_URL` pointing at 8795. Ports 3000, 8766 and 8767 were not touched.
- Page timings: one warm-up request, then 7 sequential requests per page with `urllib`; the median is reported. "Page" is the full response, including streamed Suspense content.
- Backend fetches: `backendRequest` in `frontend/lib/backend.ts` was instrumented temporarily (start, duration and bytes per fetch, logged to stdout) and the log lines were matched to each page request by time. The instrumentation is not committed.
- "Render" is the page time minus the union of the fetch intervals: the server render and Next's overhead without waiting on Python.
- Backend endpoints: 9 sequential requests each after a warm-up, median (no concurrency).
- The machine was shared: load average 5 to 9 on 14 cores. Treat milliseconds as ±25%.

**Why the user's numbers are much higher.** They were measured on `next dev` with the machine loaded. Dev mode compiles routes on demand, runs React in development mode and does not cache server modules the same way; production mode answers the same pages 3 to 6 times faster. The remaining gaps below are what production still pays.

## Before

### Pages (production, warm)

| Page | Page ms | Fetch critical path ms | Render ms | HTML B | Fetches per request |
|---|---:|---:|---:|---:|---:|
| `/` | 136 | 93 | 43 | 102,462 | 17 |
| `/?wave=1` | 96 | 72 | 24 | 98,078 | 17 |
| `/concepts` | 17 | 7 | 10 | 91,513 | 2 |
| `/cohort` | 168 | 113 | 55 | 261,872 | 5 |
| `/cohort?wave=1` | 195 | 129 | 66 | 259,326 | 5 |
| `/people/301016` | **299** | 287 | 13 | 118,296 | 7 |
| `/people/301016?wave=1` | **282** | 272 | 10 | 96,224 | 7 |
| `/people/301016/households?wave=1` | 65 | 48 | 17 | 91,752 | 3 |
| `/households/1/103046` | 75 | 64 | 11 | 155,388 | 9 |

### Backend requests per page

Start is ms after the page request began; duration is as seen by Next (concurrent requests contend for the Flask process, so they are slower than the sequential backend numbers further down).

**`/?wave=1`**, two stages. Stage 1 runs `/cohorts` (layout), `/views` and the cohort scope in parallel; stage 2 starts after the views arrive and runs the page view and six charts in parallel.

| Start | ms | Bytes | Path |
|---:|---:|---:|---|
| 3 | 11 | 15 | `/cohorts` (layout) |
| 5 | 6 | 13 | `/views?page=overview` |
| 10–12 | 48–65 | 326–1,159 | 6 × `/distribution?wave=1&concept=…` |
| 11 | 10 | 162 | `/metadata` (manifest, **8 times per request**) |
| 12 | 59 | 9,063 | `/?wave=1` |

**`/cohort?wave=1`**, one stage after the layout: trajectory, catalogue and concept title in parallel.

| Start | ms | Bytes | Path |
|---:|---:|---:|---|
| 4 | 15 | 15 | `/cohorts` |
| 6 | **127** | 2,226 | `/trajectories?wave=1&view=sankey` |
| 6 | 11 | 162 | `/metadata` (2 times) |
| 7 | 9 | 983 | `/concepts/employment_status` |

**`/people/301016?wave=1`**: page view, timeline and catalogue in parallel; then a **waterfall**: the Parents and partner panel starts its fetch only after the timeline has arrived, because the Suspense child is created after the page's `await`.

| Start | ms | Bytes | Path |
|---:|---:|---:|---|
| 3 | 13 | 15 | `/cohorts` |
| 5 | 32 | 8,745 | `/people/301016?wave=1` |
| 5 | **243** | 902 | `/people/301016/timeline?wave=1` |
| 6 | 8 | 162 | `/metadata` (3 times) |
| **251** | 27 | 1,323 | `/people/301016/relatives` |

**`/households/1/103046`**: catalogue, then view, filmstrip, cards and domains in parallel, then a **waterfall**: the network panel fetches only after those return.

| Start | ms | Bytes | Path |
|---:|---:|---:|---|
| 3 | 10 | 15 | `/cohorts` |
| 6 | 5 | 162 | `/metadata` (3 times) |
| 10 | 35 | 10,618 | `/households/1/103046` |
| 11 | 19 | 23,310 | `/households/1/103046/filmstrip?residents=1` |
| 11 | 7 | 827 | `/domains` |
| 11 | 23 | 416 | `/households/1/103046/cards` |
| **48** | 23 | 376 | `/households/1/103046/network` |

**`/concepts`**: `/cohorts` and the manifest only; the catalogue is memoised in the Next process.

The 1.9 MB catalogue itself (`/metadata/<sha>`) is not fetched per request: `catalogueReader` keeps it in memory per version. Only the 162 B manifest is fetched, once per reader call.

### Backend endpoints (sequential, warm)

| Endpoint | ms | Bytes |
|---|---:|---:|
| `/cohorts`, `/views`, `/metadata`, `/domains`, `/concepts/<key>` | 1–2 | 13–983 |
| `/` and `/?wave=1` | 19–20 | 8,311–9,063 |
| `/distribution?wave=1&concept=…` (5 of 6) | 10–17 | 326–1,159 |
| `/distribution?wave=1&concept=household_income` | 38 | 1,021 |
| `/trajectories?wave=1&view=sankey` | **95** | 2,226 |
| `/trajectories?view=sankey` (wave 4) | **149** | 2,321 |
| `/people/301016?wave=1` | 37 | 8,745 |
| `/people/301016/timeline?wave=1` | **333** (min 236) | 902 |
| `/people/301016/relatives` | 23 | 1,323 |
| `/people/301016/households?wave=1` | 26 | 26,406 |
| `/households/1/103046` | 29 | 10,618 |
| `/households/1/103046/filmstrip` | 16 | 23,310 |
| `/households/1/103046/cards` | 17 | 416 |
| `/households/1/103046/network` | 17 | 376 |

Two endpoints miss the 100 ms target: the timeline and trajectories.

### Where the timeline's time goes

cProfile (in-process, 372 ms median): 99% is `DuckDbTrajectoryReader.person`, called twice, once for the domain's rows (5 concepts) and once for the person's quality-flag rows. Each call is a single SQL statement:

- The domain statement has 41 `LEFT JOIN`s (4 `person_wave` evidence joins plus 37 concept-relation subqueries, one per concept, wave and death plan), 35 KB of SQL and 360 parameters. 164–193 ms.
- Operator time in `EXPLAIN ANALYZE` is near 0 µs per operator; the cost is a fixed overhead of about 4 ms per concept relation (binding, planning and the per-relation CTEs), linear in the number of relations. One plan alone (12 joins) takes 31–40 ms; the evidence joins alone take 7 ms; one relation alone 4.6 ms, whether scoped to the person or the whole wave (3.6 ms).
- Disabling single DuckDB optimisers changes it by at most 30%; inlining the person id instead of `unnest($persons)` saves 30%. Neither removes the cost.
- Running the five plans as separate statements in parallel cursors: 164 ms to 74 ms.
- Nothing is cached: the dataset is immutable, but every visit to a person re-reads the same rows.

### Where the trajectory's time goes

cProfile: 86 of 113 ms is the `paths` statement in `DuckDbTrajectoryReader.paths` (DuckDB), 10 ms building the trajectory in Python. The result depends only on the trajectory plan and the cohort (baseline wave and members), and is recomputed on every request.

### Ranked fixes (by measured gain)

1. **Timeline**: cache per person and plan in the trajectory reader, and read uncached plans concurrently. Person page 282–299 ms → expected under 100 ms warm.
2. **Person relatives waterfall**: start the relatives fetch with the others. About 27 ms.
3. **Trajectories**: cache `paths` per plan and cohort in the trajectory reader. Cohort page −80 to −120 ms warm.
4. **Household network waterfall**: start the network fetch with the others. About 23 ms.
5. **Overview charts**: six distributions contend for the Flask process (48–65 ms each concurrently, 10–38 ms alone). Already under target; a cache would take 30–40 ms off `/`.
6. **Manifest**: 2–8 identical `/metadata` fetches per page, all in parallel with other work; no critical-path gain expected.
7. **HTTP `Cache-Control`**: no gain. The pages are server-first; the browser fetches none of these endpoints.

## After

Same method and isolated servers, on commits `c08ce11` to `e941ce0`. Page totals come from the final build without instrumentation, two runs of 7 at load average 7 to 9 (higher than the "before" run at 5 to 9), given as run 1 / run 2. The fetch breakdowns come from an instrumented build of the same code.

### Pages (production, warm)

| Page | Before ms | After ms | Target 200 ms |
|---|---:|---:|---|
| `/` | 136 | 129 / 111 | met |
| `/?wave=1` | 96 | 107 / 97 | met |
| `/concepts` | 17 | 27 / 22 | met (unchanged; no backend work beyond the layout) |
| `/cohort` | 168 | 92 / 67 | met |
| `/cohort?wave=1` | 195 | 91 / 76 | met |
| `/people/301016` | 299 | 74 / 67 | met |
| `/people/301016?wave=1` | 282 | 66 / 56 | met |
| `/people/301016/households?wave=1` | 65 | 57 / 50 | met |
| `/households/1/103046` | 75 | 94 / 87; 80 and 93 on reruns; 57 in the instrumented run at load 5 | met; the spread is machine load (see below) |

A person page for someone not visited since the backend started (nine different people, one request each): median 123 ms, range 107 to 187 ms (before: about 300 ms for any visit).

### What changed in each page's requests

- **`/people/<pid>`**: the timeline went from 243 ms to 7–10 ms warm (Next's view). The relatives fetch now starts at +2 ms with the others instead of at +251 ms. Critical path 272 ms → 23 ms.
- **`/cohort`**: the trajectory went from 127 ms to 14–16 ms. Critical path 129 ms → 20 ms. What is left is the server render of the 260 KB page (41 to 53 ms), which carries the expanded trajectories in the RSC payload; that is phase 3 PR F1's to remove (see the 2026-11-13 audit).
- **`/households/<w>/<id>`**: the network fetch starts at +5 ms instead of +48 ms; critical path 64 ms → 39 ms in the instrumented run. The page has four to five concurrent backend requests, so it is the most sensitive to load on a single Flask process; at load 8 its total rose back to 80 to 94 ms.
- **`/`**: the six charts now cost 2–3 ms each alone (were 10–38 ms), but under the page's ten concurrent requests they still take 30–50 ms because the requests queue on the single Flask development server and the GIL. The overview view itself (26 ms alone, 64–73 ms concurrent) is now the critical path.
- **Every page**: one `/metadata` manifest fetch per request (was 2 to 8).

### Backend endpoints (sequential, warm)

| Endpoint | Before ms | After ms |
|---|---:|---:|
| `/people/301016/timeline?wave=1` | 333 | **3.9** (first visit to a person: about 60–130 ms) |
| `/trajectories?wave=1&view=sankey` | 95 | **10.9** |
| `/trajectories?view=sankey` | 149 | **12.8** |
| `/distribution?wave=1&concept=…` (5 of 6) | 10–17 | **2.2–3.0** |
| `/distribution?wave=1&concept=household_income` | 38 | 24 (Python quartiles over about 5,800 distinct values; not cached) |
| `/` and `/?wave=1` | 19–20 | 26–28 (unchanged code; load) |
| `/people/301016?wave=1` | 37 | 36 |
| `/people/301016/relatives` | 23 | 28 |
| `/people/301016/households?wave=1` | 26 | 32 |
| `/households/1/103046` | 29 | 36 |
| `/households/1/103046/filmstrip` | 16 | 19 |
| `/households/1/103046/cards` | 17 | 26 |
| `/households/1/103046/network` | 17 | 24 |
| `/cohorts`, `/views`, `/metadata`, `/domains`, `/concepts/<key>` | 1–2 | 2–3 |

Every endpoint these pages call answers warm in under 100 ms. The uncached rows moved by +10 to +50%, in line with the higher load during the second run; their code did not change.

### Caches added

| Where | Key | Bound | Invalidation |
|---|---|---|---|
| `DuckDbTrajectoryReader.person` (per plan) | `((plan,), pid)` | 4,096 | none needed: the key is the plan's whole content (sources, codes, range, bins, death states), so an edited concept is a new key; the survey is read-only |
| `DuckDbTrajectoryReader.paths` | `(plan, cohort)`; the cohort holds its baseline wave and member set | 32 | none needed: an edited cohort has a different member set, hence a new key (tested in `test_a_cohort_edit_is_not_answered_from_a_cached_result`) |
| `DuckDbValueCounts.tally` | `(plans, wave, persons, unit)` | 128 | as above (same test) |
| Next, `readManifest` in `lib/backend.ts` | none (React `cache()`) | one server request | ends with the request |

No cache keys on a cohort id or the store revision: the adapters see only the resolved people and the compiled plans, so a cohort edit or a user-concept edit can never be answered from a stale entry. Memory: each `paths` or `tally` key holds a member set (up to about 1 MB for a whole wave), so the worst case is about 160 MB if 160 distinct whole-wave cohorts are charted; typical keys share the same few sets.

### Not done, and why

- **Next fetch cache (`force-cache`) for dataset-only endpoints.** After the backend caches, those endpoints answer in 2–4 ms; the remaining cost on `/` is queueing in Flask, not the fetches themselves. Next's data cache also persists across restarts and would survive a rebuilt `nids.duckdb` (as WP-C did), which a process-lifetime cache does not.
- **HTTP `Cache-Control`.** The pages are server-first; the browser fetches none of these endpoints.
- **The timeline's 4 ms per concept relation** is spent compiling the relation SQL in `persistence/duckdb/concepts/values.py`; inlining the person id saves only 30%, and that file is being changed for user concepts.
- **Flask concurrency.** The single development-server process serialises the page's concurrent requests on the GIL. A multi-process server (for example gunicorn with several workers) would let `/` and the household page use their parallelism; it changes how the app is run, so it is left to the user.
