# Explorer protocol audit

The JSON interface now separates immutable definitions from record values. Source answers carry only `variable_id` and their raw `value`. The client resolves the definition and code label from a cached catalogue.

## Identity and caching

Source names alone are not unique: `pid` occurs in 25 definitions, and each historical household-ID source name occurs in nine modules. IDs therefore use `wave:module:source_name`, for example `3:individual_derived:w3_cwag_flg`.

`GET /metadata` supplies the current version and catalogue URL. `GET /metadata/<sha256>` serves all 8,180 definitions, curated concepts (`concepts`: sources per wave in priority order, code maps, missing and dropped codes, ranges), indicator/domain definitions, module labels, outcome/state codebooks and fixed sample coverage. Thirty-three source paths and 581 distinct codebooks are shared by reference within the catalogue. The version hashes the complete canonical catalogue, including UI definitions. A dataset/definition change followed by a backend restart produces a new URL.

The catalogue is 1,893,134 bytes before compression and **215,261 bytes with actual gzip transport**. The versioned response uses a weak ETag, `Vary: Accept-Encoding` and `Cache-Control: public, max-age=31536000, immutable`. Conditional requests return body-free 304s. The unversioned manifest is `no-cache`; invalid versions are `no-store`. The static catalogue ignores cohort selection and never sets a cohort cookie.

The client shares one in-flight/resolved catalogue promise, checks version and reference integrity, and uses the browser HTTP cache across reloads. A cold isolated browser loaded the catalogue once across profile/domain/dictionary/search requests. Reloading transferred **zero catalogue bytes**. Failed loads are evicted so retry remains possible.

Mutable saved-cohort information is separate at `GET /session`, with `no-store`. Page responses carry the active cohort ID and a server-derived saved-list revision. The client reuses the session only while both match. A cohort created in another client therefore invalidates the saved-list cache even when the active selection returns to the same ID. No record/query result is publicly cached.

## Endpoint inventory

| Endpoint | Result of audit |
|---|---|
| `GET /` | Shared module/filter definitions, coverage and outcome labels moved to catalogue. Summary counts and paginated people remain data values. |
| `GET /people/<pid>` | Source fields reduced to variable ID/raw value. Indicator definitions and source-variable objects replaced by references. Selected observation derives from the supplied history; domain and source-navigation duplicates removed. |
| `GET /people/<pid>/households` | Removed current-snapshot duplicates and all SVG documents. Page-local node, reading, link and layout tables are referenced by every wave/residency snapshot. Evidence is sent once and referenced from links. |
| `GET /households/<wave>/<hhid>` | Same compact source answers and graph representation. Keeps the actual roster, continuity edges and result values. |
| `GET /cohort` | Static state labels moved to catalogue. Selected wave derives from history. Trajectories use `[pid, state-code-array]` tuples; unused transition-count duplicate removed. Paginated records and wave counts remain. |
| `GET /variables` | Search results contain definition IDs and pagination, not repeated definitions/codebooks. |
| `GET /saved-cohorts` | Page data no longer repeats the complete saved list and shared definitions; mutable summaries come from `/session`. |
| `GET /search/suggestions` | JSON returns version plus definition IDs. Client resolves display names/labels. Legacy callers without JSON Accept keep their original response shape. |
| `GET /lookup/suggestions` | Removed derived `Person N`/`Household N` label from JSON; client constructs it from ID/kind. Actual age/gender/coverage details remain data. Legacy shape preserved. |
| `GET /lookup` | Minimal redirect target for JSON; existing redirect behavior for HTML. No definition payload. |
| `POST /saved-cohorts` | Minimal redirect target and existing cookie behavior; immutable PID membership still stored in Python. |
| `POST /saved-cohorts/activate` | Minimal redirect target and cookie update; client checks the next server session revision/scope. |
| `GET /export.csv`, `GET /cohort.csv` | Intentionally self-contained portable exports. No per-answer question-definition objects. Both compared byte-for-byte with the original service and are unchanged. |
| `GET /health` | Already minimal, unchanged. |
| `GET /metadata`, `GET /metadata/<version>` | New cacheable definition interface described above. |
| `GET /session` | New explicitly mutable, privately fetched shell state. |
| `GET /concepts/<key>/coverage` | Per bound wave: observed count, counts per state (category concepts, else null) and missing counts per reason, over everyone with a record in one of the concept's sources. Unknown keys are a JSON 404. |

All legacy HTML responses remain self-contained. Next.js consumes the JSON representation and no longer downloads or parses Graphviz markup. Python still computes layout; React renders compact geometry, labels and URLs from the graph values and navigation context.

## Measured response bodies

These are **uncompressed JSON body bytes** for fixed requests against the same database and saved-cohort store. CSV rows are file bytes. Complete paths and gzip estimates are recorded in [protocol-payloads.json](protocol-payloads.json). `scripts/audit_payloads.py` reproduces the measurement.

| Sample | Before | After | Reduction |
|---|---:|---:|---:|
| Overview | 12,673 | 11,467 | 9.5% |
| Person / derived source | 33,188 | 8,234 | 75.2% |
| Person / adult source | 339,515 | 48,570 | 85.7% |
| Household | 64,044 | 18,676 | 70.8% |
| Household history | 180,976 | 32,763 | 81.9% |
| Ambiguous household history | 626,209 | 140,882 | 77.5% |
| Cohort | 254,867 | 69,860 | 72.6% |
| Variable guide | 20,910 | 2,250 | 89.2% |
| Saved-cohort page | 1,214 | 399 | 67.1% |
| ID suggestions | 883 | 691 | 21.7% |
| Variable suggestions | 755 | 294 | 61.1% |
| Small field suggestions | 167 | 207 | 40 bytes larger |
| People CSV | 39,633 | 39,633 | Unchanged |
| Cohort CSV | 124,515 | 124,515 | Unchanged |
| Health | 39 | 39 | Unchanged |

The small field-suggestion sample grows because two short answers now carry qualified IDs plus the catalogue version. The version prevents stale label lookup across catalogue updates. This small fixed cost replaces definition text; larger variable-suggestion responses shrink. No endpoint embeds variable-definition objects or SVG documents in record responses.

Dynamic display results such as ages, relationship classifications, interview outcomes, category counts and comparison explanations remain values. They are not immutable survey definitions. Missing source definitions are explicitly represented by a null variable reference plus the source field path, rather than inventing a catalogue definition.

## Verification

- Full Python suite: **72 tests passed**, 57.473 s. Includes all 8,180 metadata definition roundtrips, identity collisions, exact answer decoding, graph/evidence/layout references, all actual cohort state-code trajectories, absent-source evidence, gzip/ETag/cache rules and two-client saved-list freshness.
- Production Next.js build and strict TypeScript checking passed.
- `scripts/verify_protocol_cache.js`: independent Python golden digest of **759** source-name/display/raw triples matches rendered cells; one metadata/session load across views; actual gzip; empty 304; browser-cache reuse after reload; compact ID suggestions and uncached bad-version errors.
- `scripts/verify_next_frontend.js`: all **11 scenario groups passed**, no page errors. Includes automatic filters, invalid-range recovery, source/roster selection, ambiguity/gaps, saved-cohort cookies, trajectories, CSV and 390px layout. Wave/residency changes still make zero network requests.
- Geometry renderer visually inspected at 390px; followed card remains 104×57px and document width remains 390px.
- Independent review found a cross-client saved-list cache issue; server-derived session revisions fixed it. Final source review and focused protocol tests passed.
- Survey database remains 182,202,368 bytes with original mtime `2026-11-12 18:27:59.006131901 +0200`.
