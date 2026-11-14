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
