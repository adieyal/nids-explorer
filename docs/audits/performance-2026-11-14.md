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

## Backend concurrency (branch `perf-backend-concurrency`)

Isolated backends on 8796–8799 over temp stores, the read-only `nids.duckdb` symlinked; Next production build in the worktree on 3106. The machine was shared and loaded (load average 5 to 19 on 14 cores), so every comparison below interleaves configurations and reports medians over the repetitions.

### Diagnosis

The overview fires ten requests at once: `/cohorts`, `/views?page=overview`, `/metadata`, `/?wave=1` and six `/distribution?wave=1&concept=…` (`DEFAULT_CHARTS`).

- **Not the server's threading.** `app.run()` uses Werkzeug's threaded server, one thread per request.
- **Not DuckDB.** Every adapter opens its own cursor per call (`connection.cursor()`), and the legacy `Dataset` opens a connection per request; DuckDB releases the GIL while it executes. No lock wraps it.
- **Not sqlite.** Requests only read the store; each read is one short connection.
- **The GIL.** py-spy under load on the request threads: about 30% of samples are inside DuckDB calls, and the rest is Python holding the GIL: the distribution statistics (`quantile`, `median`, `_observed` in `distributions/domain`), the overview `summary`, chart building and sqlite reads. In one process these run one at a time, so the requests queue: `/cohorts` takes 2 ms alone but 53 ms inside the batch, and the batch takes 63 to 129 ms against 74 to 196 ms for the same ten requests one after another.
- Alone, in process, the slowest two requests are `/?wave=1` (39 ms wall, 26 ms CPU) and `household_income` (45 ms, nearly all Python quartiles). They set the floor for the batch whatever the concurrency.

### Choice

Processes, as gunicorn workers: threads cannot parallelise Python work, and per-thread DuckDB cursors are already in place. Ten concurrent overview requests, batch wall time (median of each run's 30 rounds; 5 interleaved repetitions):

| Configuration | Batch median ms per repetition | Median |
|---|---|---:|
| Single process (Flask threaded, today) | 55.5, 39.2, 44.3, 43.6, 39.9 | 43.6 |
| 4 workers × 2 threads (gthread) | 32.4, 15.2, 25.3, 23.1, 31.0 | **25.3** |
| 4 workers × 4 threads | 37.7, 21.3, 26.9, 34.1, 33.1 | 33.1 |

An earlier run under heavier load (load 6 to 15) also tried 4 × 1 and 6 × 2; all beat the single process in every repetition (single 131, 106, 39 ms; 4 × 1 88, 39, 32; 6 × 2 95, 23, 24). 8 sync workers were slower than 4 at load 14. Four workers cover the page's parallelism (the batch is near the cost of its slowest request) without adding contention on a shared machine. Two threads per worker keep a slow request (a rule check may run 30 s) from blocking that worker's other requests, and with gthread workers gunicorn's timeout does not kill such a request.

### Before and after (ten concurrent overview requests)

| Request | Before ms (in batch, single process) | After ms (in batch, 4 × 2) |
|---|---:|---:|
| `/cohorts` | 53 | 7 |
| `/views?page=overview` | 53 | 7 |
| `/metadata` | 19 | 6 |
| `/?wave=1` | 82 | 30 |
| 5 charts | 13–53 | 5–7 |
| `household_income` chart | 49 | 31 |
| **Batch** | **43.6** (median of 5 runs) | **25.3** |

The per-request columns come from one run each, at load 10 before and load 6 after; the batch row is the interleaved median from the table above.

### Pages (production `next start`, warm; median of 7 per run, 3 interleaved runs)

| Page | 1 worker ms | 4 workers ms |
|---|---|---|
| `/` | 157, 110, 93 | 94, 87, 72 |
| `/?wave=1` | 131, 109, 119 | 79, 86, 60 |
| `/cohort?wave=1` | 135, 109, 97 | 82, 88, 76 |
| `/people/301016?wave=1` | 107, 89, 69 | 61, 59, 53 |
| `/households/1/103046` | 110, 110, 94 | 80, 87, 64 |

Every page is faster with four workers in every run, by 20 to 35% at the median. The household page, which had the most concurrent requests after the overview, gains as much as the overview.

### Guarantees

- **No stale answers across workers.** No cache keys on a per-process memo of the store. The cohort member cache keys on the cohort's version (read from sqlite in each request) and the concept revision (read from sqlite on each call); the rules matcher cache keys on the concept revision; views, domains and cohort lists read sqlite every time; the survey caches key on content (plans and member sets). `tests/test_server_workers.py` builds two apps over one temp store and checks that a cohort edit in one changes the other's cohort count, members total, trajectory size and chart total; that a user-concept edit written by another process changes a cohort over it; and that domains and views saved in one are listed by the other. Replacing the revision in the cache keys with a constant makes the user-concept test fail.
- **One migration.** `python -m explorer` migrates the store in a spawned process before gunicorn forks the workers; each worker's `create_app` then finds the schema current and returns before taking any lock. The existing migration is not safe when run concurrently: in a stress test (8 processes migrating one legacy store, 15 rounds), 12 of 120 failed with `database is locked` or `disk I/O error` at COMMIT. With the store migrated first, 80 concurrent `create_app` starts and 120 concurrent `migrate_store` calls all succeeded.
- **No forked DuckDB connections.** The master never opens DuckDB (the migration runs in a spawned process), and there is no `--preload`; each worker opens its own connections in `create_app`. Checked on the real file: the master holds no `nids.duckdb` descriptor, and each of the four workers holds one.
- **Memory and startup.** Each worker holds about 240 MB when warm and 245 to 330 MB after a short browse, as its bounded caches fill; the master holds 57 MB, and multiprocessing's resource tracker 15 MB. Four workers use about 1 to 1.4 GB in all. The first answer comes about 8 s after start (median 7.8 s over 5 starts at load 5 to 8), against 4.2 s for a single process: the migration process starts first, then four workers warm in parallel.

## Life events, cold (branch `perf-events-cold`)

Isolated backends only: in-process `create_app(<temp store>, warm=True)` driven by Flask's test client, and gunicorn (4 × 2 gthread, `explorer.__main__.Server`) on 8797 over temp stores, the read-only `nids.duckdb` symlinked. `main` was measured from a `git archive` copy of `main` in `/tmp`. The machine was shared and loaded (load average 6 to 16, and 25 in one gunicorn run), so the figures are medians of interleaved runs.

### Diagnosis (measured on `main` before any change)

A life-events timeline reads 12 plans for one person (the 9 events, plus `interview_outcome`, `age` and `highest_education` for the flags), one statement per plan, 8 at a time.

- **The cost is per person, not per process.** In process, the first life-events timeline took 214 to 557 ms (median 411) and a different person afterwards 200 to 397 ms (median 326). The same person again took 19 ms (the per-person cache). There is no large first-use cache: the cold request is simply the first person's cost. (The 3.5 to 4.4 s in the brief came from a loaded 4-worker server; under gunicorn at load 8 to 25, `main` took 0.65 to 1.23 s for a first timeline.)
- **Each event statement recomputes its inputs for the whole wave.** A derived relation scopes only its `population` CTE to the person; each input (`_leaf`, relatives, `moved`'s household links) is read with `persons=None`. Run one by one, an event plan took 150 to 825 ms per person: `event_moved_household` 635 to 825 ms (it computes `LINKS_SQL` three times, about 6.5 M rows through its operators), the school events 450 to 805 ms, the others 150 to 620 ms. The 12 plans sum to 4 to 5 s per person; run 8 at a time, 0.3 to 1 s.
- **Not SQL preparation.** Unlike the earlier timeline fix, `PREPARE` alone takes 4 to 11 ms per event relation, and the optimiser 3.6 ms; no single optimiser rule is worth more than 30% when disabled. A whole-wave relation spends 40 to 125 ms in execution (operator time 56 ms for `event_job_lost` wave 3, a two-input flag), so per-person scoping of the statement does not help: the cost is the inputs' whole-wave joins.
- **Python is small.** Building the SQL took about 30 ms per timeline; the rest is DuckDB.
- **State counts** (`/distribution/states`, nine events, `yes`): 1.3 to 1.7 s cold (median 1.44 s), 15 ms warm. They compute the 28 event relations (9 events × waves 2 to 4, and `event_death` in wave 1) one after another, then turn about 715,000 ids into Python sets.

### Fix

1. **Each derived or relation plan's relation is read once per process, for the whole wave** (`persistence/duckdb/concepts/materialised.py`, `MaterialisedRelations`), and later statements read it as a pandas frame registered on their cursor. The trajectory reader joins the frame instead of the compiled relation. Temporary tables and in-memory attached databases could not be used: a temporary table is visible only to the cursor that made it, and a read-only DuckDB refuses `ATTACH ':memory:'`. pyarrow would have been the natural frame format but is not a dependency. The frame is exact: strings are DuckDB ENUMs built from the values present, so `.df()` makes categoricals without a Python string per row, and they are read back as VARCHAR. A NaN value is carried in a flag column, because pandas turns NaN into NULL. `tests/test_duckdb_materialised.py` checks every wave of a household formula, a relation concept and two events against the compiled SQL, for everyone and for a set of people. Breaking the household scoping fails 8 of its subtests.
2. **State counts read each state's people straight from the frame** (numpy codes, no SQL): 3.6 ms per plan against 21 to 29 ms through a registered frame.
3. **The life events are warmed, once, before the fork.** Warming in each worker cost 2 to 3 s per worker when four start together (the work is CPU-bound and done four times), and overlapping it with the other warm steps did not help. Instead, the spawned process that already migrates the store (`composition.prepare_store`) also reads the 28 frames, 8 at a time, and returns them pickled; the master hands them to every worker (`create_app(seeds=…)`), which finds them all in its warm step (0.01 to 0.05 s). A single-process app (`--workers 1`, tests) warms its own frames, about 0.65 s.

### Before and after

In process, 5 interleaved runs each (load 7 to 8):

| Request | `main` median (range) ms | Branch median (range) ms | Target |
|---|---:|---:|---|
| First life-events timeline in a process | 411 (214–557) | **251** (204–381) | < 300: met at the median, 2 of 5 runs over |
| A different person afterwards | 326 (200–397) | **198** (153–266) | — |
| The same person again | 19 | 19 | < 100: met |
| State counts, nine events, cold | 1,437 (1,320–1,733) | **187** (142–348) | < 500: met |
| State counts, warm | 15 | 20 | — |

Gunicorn, 4 workers, a first request to a fresh server. Requests may land on different workers, so each is a cold worker:

| Run | First timeline s | Second person s | State counts cold s | All workers ready s |
|---|---|---|---|---|
| Branch, seeded (load 9 to 15; 4 starts) | 0.31, 0.39, 0.40, 0.44 | — | — | 7.9, 9.5, 11.0 (interleaved below) |
| Branch, no relation warm-up (same runs) | 0.99, 1.01, 1.21 | — | — | 9.3, 9.5, 9.7 |
| Branch, warm-up in each worker (same runs) | 0.42, 0.46, 0.50, 0.58 | — | — | 11.3, 11.4, 13.3, 14.0 |
| `main` (load 8 → 25; 4 starts) | 0.65, 0.75, 1.20, 1.23 | 0.64, 0.73, 0.88, 1.07 | 2.30, 2.72, 4.02, 6.40 | 17.0, 17.9, 18.3, 26.7 |
| Branch, seeded (same runs) | 0.70, 0.93, 1.08, 1.27 | 0.56, 0.57, 0.80, 1.31 | 0.41, 0.45, 0.49, 0.70 | 16.8, 17.9, 18.7, 21.8 |

The last two rows were taken while another process drove the load from 8 to 25; only the state counts separate clearly there. A first timeline in a fresh gunicorn worker costs a new person's 12 statements (about 200 ms in process) plus that worker's own first-request overhead, so at load 9 to 15 it was 0.31 to 0.44 s: the 300 ms target is missed under gunicorn on a loaded machine.

### What is left in a new person's timeline

About 200 ms in process: 12 statements, each 4 evidence joins and 8 wave readings, run 8 at a time. Materialising every plan, raw ones included, did not change it measurably: in alternating runs of 7 new people, events only gave medians of 527 and 219 ms, every plan 294 and 333 ms. Registering frames costs a fixed 1 to 1.5 ms each, about 50 ms per timeline in total, under the GIL. Going further would mean reading a person's whole timeline in fewer statements, or without SQL. That is a different design, not attempted here.

### Caches added

| Where | Key | Bound | Across workers |
|---|---|---|---|
| `MaterialisedRelations` (read here) | the `ValuePlan` | 128 frames, about 0.8 MB each (28 life-event frames: 23 MB) | correct: the plan holds the concept's whole definition (inputs, sources, codes, range), the survey is read-only, so an edited concept is a new key in every worker |
| `MaterialisedRelations` (seeds from the preparing process) | the `ValuePlan` | the 28 life-event frames, outside the bound | as above; a seed no worker asks for (a life event redefined after start) is unused memory, never answered. `tests/test_server_workers.py::SeedTests` seeds an app from a spawned `prepare_store` and checks two timelines and a state count against an unseeded app; rotating the seeds between plans fails it |

### Startup

Median all-ready over interleaved 4-worker starts at load 8 to 15: no relation warm-up 9.5 s, seeded 9.5 s (7.9 to 11.0; the preparing process takes 1.7 to 2.3 s against 1.4 to 2.0 s for migrating alone), warm-up in each worker 11.4 to 14.0 s. In process, `create_app(warm=True)` grows by about 0.65 s.
