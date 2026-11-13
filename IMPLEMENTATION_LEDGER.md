---
last_updated: 2026-11-13
---

# NIDS workspace delivery

Task: download and organise the discovered Dropbox datasets, consolidate waves for person and household navigation, review the data, and propose an explorer. Building the explorer is phase two and outside this delivery.

Preserve: original downloads and codes, variable/value labels, multiple roster memberships, source versions, non-response and missingness. Never invent a permanent household identifier.

| Unit | Status | Evidence |
|---|---|---|
| Download | PASS | 92 files including the additional aggregate Nids_w3.csv; 1,785,080,275 bytes; every local size and Dropbox block hash verified |
| Consolidate and validate | PASS | 56,375 persons; 161,857 unique person-wave records; 38,537 unique household snapshots; all 158,990 roster memberships preserved; 32,100 continuity edges |
| Review and explorer proposal | PASS | Independent source/value/hash review; final navigation checks; rendered proposal checked at widths 390 and 1280 and in dark mode |

Excluded downloads: macOS resource forks, old virtual environment, notebook checkpoints, decorative PNGs, and generated graph directory. Source Graphviz files, CSVs, Stata/SPSS alternatives, scripts, and legacy Refine archive included.

## Executed evidence

- `uv run python scripts/verify_downloads.py`: PASS, all 92 source files match Dropbox sizes and hashes. Independent reviewer also rehashed them.
- `uv run python scripts/build_dataset.py`: PASS, all eight modules for all four waves plus latest link file imported; key, coverage and linkage checks recorded in `data/derived/validation.json`.
- `uv run python scripts/export_refine.py`: PASS, 23,711 rows / 20 visible columns / 747 history entries. Legacy IDs kept separate.
- `uv run python scripts/validate_dataset.py`: PASS, all eight documented SQL examples, all profile label fields over every row, null and unlabelled codes, unique profile keys and the four-destination continuity example.
- `uv run python -m compileall -q scripts`: PASS on the final source files.
- Independent read-only `EXCEPT ALL` comparisons found no field-value loss across all 32 imported wave-module inputs. No non-key household module column collisions found.
- Visual-explainer renderer: PASS, five figures, no reported visual problems, inspected contact sheets at 390/1280 and dark mode.

Review caught a real null-label JSON path failure; fixed with null-propagating paths and explicit unlabelled-code fallbacks. Rebuilt the canonical database and executed the full documented queries after the fix.

The independent reviewer reopened the final rebuilt database and reran all eight examples, full-table label decoding and the navigation validation: PASS, no outstanding findings.

## Acceptance

| Requirement | Artifact/evidence | Status |
|---|---|---|
| Download and organise sources locally | `data/raw/dropbox`, verified `manifest.jsonl`, README file map | PASS |
| Consolidate waves and follow people | `nids.duckdb`, portable Parquet exports, stable PID, unique person-wave keys | PASS |
| Find household members | Full membership table, readable profile view, executed household/member queries | PASS |
| Follow household continuity | Wave-specific snapshots and all shared-resident edges, including branches | PASS |
| Review data and propose an explorer | `docs/DATA_REVIEW.md`, rendered `docs/explorer-proposal.html` with actual examples | PASS |

The explorer itself, survey-weighted inference, full cross-wave questionnaire harmonisation and legacy release crosswalks remain outside this phase. The source files represent the discovered Dropbox releases, not verified latest releases.

## Phase two: local explorer

User approved building the proposed explorer. Preserve all source and derived datasets; open DuckDB read-only. Maintain stable person IDs, wave-specific household IDs, all roster membership, source labels and special codes. Keep summaries unweighted and income nominal with full-imputation policy visible.

| Unit | Status | Completion evidence |
|---|---|---|
| Person and household navigation | PASS | Actual-browser person → household → member → return; four waves, no-evidence/roster-only records; non-resident return view retained |
| Household continuity | PASS | Incoming/outgoing edges and supporting shared PIDs; split/merge cases verified against source SQL |
| Summary dashboard | PASS | Six descriptive charts; common filters, intersecting range drill-downs, sortable list, export selection/order parity |
| Variable guide and source detail | PASS | Names/definitions/category search; raw values and per-wave codes; roster inspection scoped to full membership key |
| Browser verification and review | PASS | Eleven real-dataset tests, independent review PASS, 1440×1000 and 390×844 browser checks, actual CSV download compared to SQL |

### Phase-two evidence

- `uv run python -m unittest discover -s tests -v`: 11 tests PASS on final source, no mocks or dataset changes.
- `uv run python scripts/validate_dataset.py`: all eight original documented SQL examples and dataset navigation checks still PASS.
- `uv run python -m compileall -q explorer tests`: PASS.
- Independent review checked all four wave totals and chart denominators against SQL, 28 original source module routes, 3,024 filtered income-sorted export records, roster grain, sentinel categories, multiple memberships and split/merge support. Final verdict: PASS.
- Executed Playwright journeys covered person/household/member/return, four-destination continuity, non-resident return through a wave change, range drill-down, sorting, actual CSV download, variable definitions and codes, raw numeric values, deceased-parent category and roster-only source fields.
- Actual browser-exported CSV: exactly 4,202 independently selected PIDs for wave-4 ages 20–24, in descending-age order. No extra or missing IDs.
- Inspected desktop and mobile screenshots. Overview, person, household and variable guide all have document width 390 at viewport width 390. Screenshots and downloaded CSV are under `data/cache/explorer-qa/`.
- Canonical DuckDB file retains its phase-one modification time, 2026-11-12 18:27:59 +0200. Every explorer connection uses `read_only=True`.

Review fixed three substantive defects before acceptance: histogram range replacement widened selections; positive parent/partner sentinel values looked like PIDs; continuous source values with missing-code labels looked like unlabelled categories. Also preserved all-listed return navigation and exposed roster-only source records at `(wave,hhid,pid)` grain. Regression coverage exercises each.

Twelve explorer production files were added. Flask is locked in `pyproject.toml`/`uv.lock`. No source datasets, derived datasets, remote branches or external hosting were changed. Weighted inference, inflation adjustment, new waves and full variable harmonisation remain outside this delivery.

## ID autocomplete

PASS: added a bounded prefix endpoint and local combobox script for person/household ID lookup. Suggestions preserve the global person index and wave-specific household identity. Cancellation and generation checks suppress stale results; native submission remains available on failure.

Evidence: 14 integration tests PASS; independent review PASS; node syntax check PASS. Actual browser checks passed keyboard selection/dismissal, pointer selection, preserved filters, no-match/short-prefix states, a deliberately slow stale response, unavailable suggestions with successful manual submission, and touch selection on a 390px viewport. Desktop/mobile popup screenshots were captured. This work was completed before the user requested domain grouping and percentile context.

## Domain profiles and comparison context

User requests six thematic domains instead of long source-field lists, plus graphical context for the current person's standing. Implement education, family/household, work, finances, health and housing. Preserve raw source inspection as a secondary disclosure. Numeric comparisons must use usable same-wave values with explicit denominators, missing-code exclusions and tie handling. Categorical responses show frequency, not an invented percentile. Household comparisons count households once.

Status: PASS. Six domain tabs and 16 curated indicators replace the primary raw-field list. Original fields remain available in a secondary disclosure. Same-wave numeric comparisons show midrank markers, median and below/equal/above shares; categorical cards show frequencies and highlight the current response.

Evidence: all 22 real-dataset tests PASS. Independent review confirmed every indicator mapping against all four source releases, numeric usable denominators/ties/medians/midranks against SQL, category totals, unique-household comparisons, negative net worth retention, missing/uncollected states, child comparison groups and explicit household selection. Thirty additional route cases passed; final review verdict PASS.

Actual browser checks: six domain links; three finance cards; example income at percentile 15.0; education response share 19.6% highlighted without a numeric percentile; raw disclosure collapsed by default and open when requested; selected domain retained through wave changes and raw inspection; child health comparison caption; original household/member return journey. All six domains fit a 390px viewport. Inspected desktop and mobile screenshots, retained under `data/cache/explorer-qa/`.

Final focused route checks confirmed household-context provenance for both canonical link-file and roster-only associations. Compile and JavaScript syntax checks PASS. Comparisons remain unweighted, current-record inclusive and independent of overview cohort filters; no age matching, inflation correction or clinical interpretation was added. No source/derived datasets were modified.

## Fixed baseline cohorts across waves

User requests following a cohort, for example people employed in wave 1, through waves 2–4. Preserve the baseline PID set and denominator. Never reapply baseline filters to later-wave values; never classify missing work status as unemployment/inactivity. Keep recorded death, no wave evidence and missing employment separate, with interview outcomes available.

Status: PASS. Linked cohort-history page from overview/navigation, same-person wave compositions, employment breakdown and person drill-down, plus full-cohort long-form CSV. Source/derived datasets stay read-only; inference and weights remain out of scope.

Evidence: `uv run python -m unittest discover -s tests -v` passed all 29 tests, including seven new cohort tests. Independent review verified exact counts, constant PID membership/denominators, 24,012 slots for the 6,003 wave-1-employed people, six additional baseline selections, missing/deceased distinctions and source code meanings. Final review verdict: PASS, no substantive findings.

Executed browser journey: overview → fixed cohort → wave-2 unemployed segment (440) → person → Work domain → wave 4 → return to original baseline/wave-2 group → wave-4 unemployed group (365). Baseline remained 6,003. Browser CSV download independently matched the same 6,003 PIDs at each of four waves, every slot and wave-4 counts. Export intentionally covers the full original cohort regardless of displayed subgroup.

Inspected desktop composition, selected-wave cards and mobile screenshots; empty/last-wave/overview/person routes fit 390px without page overflow. Mobile follow-up selection shows the expected 2,509 employed at wave 2. Evidence retained in `data/cache/explorer-qa/nids-cohort-*`. Compile checks pass. Recorded employment is point-in-time, not continuous employment; no missingness, death or inactivity is counted as unemployment. Questionnaire/proxy coverage and unweighted interpretation remain explicit.


## Person trajectories, saved cohorts and responsive interactions

Status: PASS. User requested actual person movements across all waves, reusable named cohorts, and automatic filters/search without document reload. Follow-up request adds a reference wave: keep each PID's colour from that wave across all columns so mixing is visible.

Implementation: complete unsampled PID paths, one dot per person-wave slot, actual adjacent-wave transition counts, whole-path group/person highlighting and reference-wave colour blocks. Reference changes recolour and reorder dots within actual groups without altering membership/counts. Saved cohorts retain their definition and immutable PID snapshot in separate local `data/cohorts.sqlite`; active scope applies to overview/export, fixed histories and named domain comparison distributions. Global record lookup and complete household rosters remain navigable. Names are unique case-insensitively. Combined unemployment is available as a baseline filter.

Responsive navigation fetches and replaces content, updates URLs/history and reinitialises controls. Filters/selectors apply automatically; text input is debounced. Search/field autocomplete and cohort PID autocomplete cover the additional inputs. Original submit controls remain without JavaScript. Error responses retain the current selection. Cancellation prevents stale results and clears busy state.

Independent review PASS after fixing pending debounce overriding navigation, canceled invalid inputs leaving busy state, and a browser-found duplicate blur submission that lost focus. No data/persistence/denominator defects remained. JavaScript syntax and Python compile checks passed.

Executed browser evidence:
- W1-employed cohort has 6,003 unsampled paths; W2 unemployed to W3 employed highlights the exact 199 matching PIDs; an individual path retains all four states.
- Created a test-only named W1 unemployed-under-25 cohort in a separate temporary SQLite store: 955 PIDs; persisted after reload and remained active across overview/history navigation. Default user store contains no QA cohorts.
- Document marker survives filters, named saving, navigation and person drill-down. Guide/source search each repopulate eight suggestions, retain input focus and update results without submit. Browser Back restores the cohort with controls reinitialised.
- Deliberately delayed requests: navigation cancels pending old input debounce; invalid replacement input cancels loading cleanly; a valid subsequent edit recovers automatically.
- Full W1 baseline renders 31,141 people at all four waves. Instrumented actual canvas dot fills after selecting W3 reference: each of six colour totals equals the corresponding W3 group count times four. Selected-person count stays one when reference changes.
- Inspected reference-W2 desktop mixing and reference-W3 mobile controls. At 390px, page width is 390; the diagram scrolls within its 352px container (canvas 1,130px). Screenshots retained as `data/cache/explorer-qa/nids-mixing-*.png`.

Canonical DuckDB remains 182,202,368 bytes with unchanged modification time 2026-11-12 18:27:59 +0200. No source/derived survey dataset was modified. Saved scope is local exploration state, not an access-control mechanism; comparisons remain unweighted. Reference colouring is descriptive observed group membership, not a fitted Markov model.


Final acceptance: `uv run python -m unittest discover -s tests -v` passed all 34 real-dataset tests in 34.644s.

| Requirement | Implementation | Executed evidence | Status |
|---|---|---|---|
| Actual person movement across waves | cohorts.py + trajectories.js | 6,003 paths; 199 exact transition PIDs; full 31,141-person render | PASS |
| Selectable fixed reference colours | trajectories.js + trajectories.html | Six actual canvas colour totals equal reference-state counts times four | PASS |
| Durable named groups reused throughout explorer | saved.py + Dataset scope + domain peers | Snapshot persistence, dedup, export and benchmark tests; browser save/reload/navigation | PASS |
| Automatic responsive filters and autocomplete | navigation.js + suggestions.js + lookup.js | No-reload marker, focus/options, Back, delayed cancellation and recovery | PASS |
| Preserve survey data and existing navigation | Read-only DuckDB + separate SQLite | 34 tests; unchanged canonical file size/mtime; member/source journeys | PASS |


## Pagination performance investigation and fixes

Status: PASS. User reports multi-second table pagination. Reproduced overview Next at 999ms in browser; HTTP requests ranged 0.7–1.1 seconds. The explicit median-under-400ms probe failed before changes. Profile: a 902ms request spent 640ms in summary, 101ms listing people and 91ms opening DuckDB. Each chart bucket re-expanded the label-enriched view, around twenty summary queries per click. Cohort table additionally rebuilt histories and resent the entire diagram: 2.047 seconds / 2,681,058 bytes. Variable pagination was already 39ms.

Fix: age buckets share the totals scan, household size/income share one distinct-household scan; summaries use raw person values and apply dictionary labels to category results. Person pagination applies labels only to returned rows, preserving the original profile's fallback/missing behavior. An idle app-lifetime read-only connection keeps DuckDB's catalog available; request connections and temporary scope tables remain separate. No thread-count changes (measured smaller pools were slower). Connection reuse is consistent with DuckDB's official performance guidance, https://duckdb.org/docs/current/guides/performance/how_to_tune_workloads .

Cohort pagination now requests/replaces only `cohort_people.html`, with complete HTML/no-JS fallback preserved. The four most recent immutable histories are cached by baseline filters and exact saved member tuple. Fragment responses vary on their request header and disable HTTP caching. Original diagram DOM, reference wave, highlighted person and scroll remain unchanged. Page errors leave the old content intact and retries recover. Caches expire on app restart; stop the explorer before rebuilding the canonical database.

Evidence:
- Exact before/after comparison: 20 summaries across four waves, employment/age/size/income/unknown/empty cases, unscoped and saved scopes; all 60 three-sort table pages identical.
- `uv run python -m unittest discover -s tests -v`: 37 tests PASS in 19.700s. Three new tests verify profile label parity in every wave, exact fragment/full-table parity, and concurrent independent saved memberships through shared app cache/connections.
- Independent read-only review PASS, including every distinct gender/education/employment code in all four waves with zero label mismatches; cache keys, request isolation, household deduplication, range boundaries and cancellation/error handling inspected.
- `uv run python scripts/benchmark_explorer.py`: overview HTTP pagination 100.5/108.9/105.6ms; cohort 15.3/12.8/14.5ms and ~14KB payload rather than 2.7MB. Both median-under-400ms gates pass. Initial cohort/diagram remained 2,061ms, explicitly reported separately.
- Browser overview Next 195/207/214ms, original document retained. Cohort Next 94/81/75ms; exact canvas element retained, reference wave2, selected person and scroll unchanged. Failed-request preservation and retry recovery passed. Mobile pagination retained diagram and viewport width390 without document overflow.

Production changes limited to data.py, app.py, navigation.js and cohort template/partial, plus benchmark script and tests/docs. No dependencies, survey tables or raw/derived data changed. Initial full-diagram load and browser Back (full-content route) remain opportunities for another pass.


## Show every wave independently of selection wave

Status: PASS. User requests all four waves even for a cohort defined in wave 3/4. Baseline selection and saved PID snapshots stay fixed. Histories now give every selected PID four observation slots; earlier missing records remain No wave evidence. Observation selection, person return breadcrumbs and CSV export allow earlier waves. Default reference colour stays the baseline wave; all four reference choices are available. Updated guidance and removed the obsolete last-wave warning.

Evidence: new real-data regression initially failed with [3,4] rather than [1,2,3,4]. Full suite now38 tests PASS in36.039s; later-baseline3/4 tests verify exact original PID sets, constant denominators, all four slots and early missing records. Saved wave4 snapshot CSV additionally verifies8 slots for2 exact PIDs while retaining baseline_wave4. Independent read-only review PASS. Actual browser: wave3 cohort still42,736 people, waves1–4, initial reference3; selected wave1, opened person and returned to baseline3/wave1; subsequent fast fragment pagination retained all4 waves/reference3. Inspected desktop screenshot under data/cache/explorer-qa/nids-all-waves-baseline3.png. Survey data unchanged.


## Reference-wave redraw performance

Status: PASS. User reports slow reference-colour changes. Browser reproduced 493/470/436/456ms synchronous event handling on the42,736-person cohort (170,944 dots), with no network requests. Isolated24 repeated sorts cost33ms; suppressing dot painting reduced a356ms redraw to124ms. The bottleneck was main-thread layout/object work and one canvas fill per circle.

Only production file changed: trajectories.js. Build wave/state member indexes once; place reference-colour/PID groups in one linear pass into coordinate arrays. Draw separate circular subpaths in six colour batches (twelve opacity batches when highlighting); retain selected PID paths and hit testing using the same coordinates. Remove redundant initial layout and redraw. No sampling, server/cache/data changes or dependencies.

Evidence: same cohort initially92/77/81/78ms after optimization. Durable browser harness `scripts/benchmark_trajectories.js` separately measures uninstrumented reference changes and verifies primitive counts on additional redraws:68/113/145/84ms, median98.5ms, zero HTTP requests,170,944 dots each time, six fill calls rather than170,944. Under150ms median gate PASS. Per-dot instrumentation adds substantial observer overhead and is excluded from timed samples.

Isolated original/updated renderers matched all170,944 circle positions (Float32 precision), radii and colours for each of four reference waves with zero mismatches. Actual browser clicking a dot selected the expected PID; selected person survived reference changes; W2 unemployed→W3 employed highlighted the expected678 original members. Inspected screenshot at data/cache/explorer-qa/nids-fast-reference.png. Independent read-only reviewer PASS; both JavaScript files pass node syntax checks. Backend was unchanged; earlier38-test gate remains applicable. Large selected groups still draw individual path strokes; no claim that every possible selection now redraws below150ms.


## Bitmap dot layers and raster-inclusive measurement

Status: PASS. User still perceived sluggish reference changes and suggested canvas. The chart already used Canvas2D; the earlier benchmark measured only synchronous handler work and understated visible latency. Forced canvas readback exposed634–941ms of total pending painting despite75–142ms handler times. This corrects the earlier performance conclusion: vector-circle rasterisation remained expensive.

Production change limited to trajectories.js. Build antialiased circular masks once, composite each actual person's dot into ImageData, upload to an offscreen canvas, then draw the dot layer in one image operation at physical-pixel dimensions. Cache the four ordinary reference layers within the chart instance. Highlighted groups generate uncached layers with the same source-over opacity rules; selected-person vector paths and larger dots stay separate. No survey/state/membership/sampling change. Fractional circle centres are quantized to1/8 physical pixel, with8x8 subpixel mask coverage. This slightly changes edge antialiasing; every person and layout position remains represented.

Executed evidence:
- Updated durable browser benchmark includes forced raster completion and two animation frames. For42,736 people /170,944 dots atDPR1, first uncached waves1/2/4 painted49/41/53ms; already-cached wave3 painted19ms. Repeated waves painted19/12/12/19ms, median15.5ms; next-two-frame timings33–39ms. Zero HTTP requests. Both75ms cached-median and200ms all-paints gates pass.
- SeparateDPR2 context: first paints116/101/97ms, repeated36/37/38ms,2260px physical canvas width. Cache/coordinate scaling remains correct.
- Original vector and new bitmap canvases compared pixel-by-pixel across all reference waves: mean channel difference1.10–1.34 on0–255 scale; only0.005–0.0095% channels differ by more than32. Differences are circle-edge antialiasing. Inspected new screenshot under data/cache/explorer-qa/nids-bitmap-reference.png.
- Actual native click on the first employed dot selected the expected PID; selecting by ID and changing reference retained the person. Fractional-coordinate hit test also returned the exact expected PID. At dense subpixel spacing, native integer mouse positions can choose an adjacent dot, as before; exact-ID navigation remains available.
- W2 unemployed→W3 employed still selected678 members; including path painting, reference change took98ms for that group. Table pagination retained the original canvas, cache and selected person.
- Independent read-only review PASS on compositing, caches, highlight/selection exclusion, DPR and lifetime. JavaScript syntax checks pass. Backend unchanged; no server restart or data rebuild required.


## Person-click selection performance and stationary diagram

Status: PASS. User reports sluggish clicking a person in the wave diagram. Unlike ordinary reference changes, single-person selection bypassed the bitmap cache and regenerated all170,944 dimmed dots. Four distinct selections each uploaded a new ImageData bitmap, taking27–45ms handler /30–47ms including painting (initial selection76ms). Separately, inserting selected-person details moved the canvas49px, so subsequent clicks could miss.

Only production change: trajectories.js. Single-person selection reuses the ordinary reference bitmap at muted opacity, then draws the existing vector path and four larger selected dots. Group masks continue to use their actual member sets. Exact-ID lookup uses the PID map; selecting the already selected PID skips repaint while restoring valid tracing status. Native canvas clicks compensate document scroll by the details-height delta to keep the diagram stationary.

Evidence: durable browser benchmark `scripts/benchmark_person_selection.js` selects four distinct PIDs301048/301056/301073/301105. DPR1 paints7/6/5/5ms; DPR2 paints16/14/14/15ms. Zero new bitmap uploads, zero requests, zero canvas screen-position movement. Each advances to the next two animation frames in33–34ms. The benchmark fails on bitmap rebuilding, non-distinct IDs, >50ms paints or >1px movement.

Selected-person original/new canvas pixel comparison: mean channel difference0.083 on0–255 scale, maximum2, same correct tracing state. Native clicks and ID selection, reference changes,678-person transition selection, reset to42,736, and invalid ID→same valid selected ID recovery executed. Independent review caught the stale error on the same-PID early return; fixed and browser verified. Full person-profile opening measured separately at183ms. Inspected selected-person screenshot under data/cache/explorer-qa/nids-fast-person-selection.png. JavaScript syntax checks PASS; backend/data unchanged.


## Normal diagram contrast

User reports washed-out unselected diagram. Increased normal aggregate-flow opacity from16% to45% with a darker neutral stroke; strengthened panel outlines and count labels (12px), and normal/selected dot opacity from85% to95%. Normal-dot and muted-opacity constants are shared so the fast selected-person backdrop still uses the correct10% opacity. Deliberate selection dimming stays intact; no data/layout/caching changes. JavaScript syntax PASS; inspected full rendered42,736-person normal view, retained at data/cache/explorer-qa/nids-stronger-contrast.png. Styling-only change; no additional backend tests needed.


## Actual origin-coloured paths instead of aggregate connectors

User finds aggregate connector curves uninformative and prefers brighter actual-person paths coloured by starting cluster. Removed neutral aggregate curves from the ordinary view; actual selected PID paths remain. Preserve existing reference-wave semantics: the person's selected reference state determines their line colour throughout all four waves, matching the dots. Increased group path opacity12%→65%, width0.7→1.2px; single-person paths unchanged. Counts are painted above paths with small background plates so flows do not obscure whole-cohort labels. Updated guidance no longer claims line width encodes counts; it instructs selecting a transition/person to see paths.

Browser: W2unemployed→W3employed selected678 people. Captured all2,034 adjacent segments; per-origin-colour counts597green/390blue/477orange/357unknown/213no-evidence exactly equal each matching reference-wave group times3. All group strokes use65% opacity and1.2px width. Inspected screenshot in data/cache/explorer-qa/nids-brighter-coloured-paths.png. Independent read-only review PASS. Person-click benchmark remains8–12ms painted, zero bitmap uploads/requests, zero movement. JavaScript syntax PASS. No data, cohort membership or coordinate changes.


## Visible context dots and hover feedback

Status: PASS. User requests less-dim dots while tracing a person plus hover darkening. Increased muted dots10%→50% opacity for both singleton and group views, preserving95% emphasis on selected people. Added a separate pointer-transparent hover canvas and a viewport-constrained tooltip with PID, actual wave/group and click guidance. The hovered dot is enlarged and darkened using its reference colour. Pointer events coalesce with requestAnimationFrame; hover never repaints the base chart or recreates bitmaps. Tooltip/overlay clears on leave, scroll, Escape, base redraw/reference change and navigation disposal. Touch hover is ignored; taps keep existing click behavior.

Replaced full-coordinate scans with regular-grid nearest occupied-cell lookup shared by click/hover. Per-layout placed indexes retain actual PID order. Independent review found the short-final-row edge miss; added the previous full row as a candidate. Isolated original/new click lookup compared488 seeded jitter/partial-row edge coordinates across all four reference waves, zero PID mismatches. Reviewer final PASS.

Browser hover benchmark200 pointer movements→one overlay paint, zero base redraws/bitmap uploads,0.6ms callback (DPR1) /2.5ms (DPR2). Hovered and clicked PIDs agree. Person selection benchmark remains6–7ms painted, no bitmap uploads/requests or chart movement. Navigating away leaves zero overlay/tooltip nodes; returning creates one. Mobile390px: wave4 hover after horizontal scroll shows the correct ID/wave, tooltip remains within viewport and document width stays390. Reference change dismisses it. Inspected desktop/mobile screenshots under data/cache/explorer-qa/nids-hover-*.png. Both JavaScript syntax checks PASS. No backend/data changes.


## Hover tracks the current dot without a frame delay

Status: PASS. User reports hover dot trails cursor. Reproduced immediateFeedback=false immediately after pointermove: the RAF queue deferred highlighting. Removed the RAF queue; update synchronously using the latest coalesced sample. Smaller darkening marker without a halo snaps to the dot; tooltip anchors to that dot and remains stationary within its hit area. Same-slot movement does no painting/layout work. Clear only the previous marker bounds. Resize now also clears hover state, alongside existing scroll/leave/Escape/redraw/disposal behavior.

Updated browser regression:200 movements all show immediate feedback, zero scheduled frames, zero base redraws/bitmap uploads; median0.3ms/p950.4ms per event in normal context. Twenty repeated moves over the same slot do not repaint. Hover/click PID agreement and leave/reference clearing passed. Independent source review PASS. JavaScript syntax PASS. No source data/backend changes.


## Family structure in household snapshots

Status: PASS. User requests a visualization of parent/child and marital relationships in every household. Added typed family graph construction/rendering in explorer/family.py, a household section/template, graph styling and SVG-aware local navigation. Reuse roster-view and household/person return context. Every snapshot gets a diagram or explicit empty-view explanation.

Source rules: explicit same-wave mother/father IDs from roster and individual-derived fields are merged when equal; conflicting PID claims remain separate with source notes. Partner-ID claims deduplicate by unordered pair; same-wave marital evidence distinguishes marriage, cohabitation and unknown/conflicting partner status. Do not infer couples from shared children. Status/sentinel codes44/66/77/0 and negative codes never create relatives. Keep one-hop external/non-resident nodes explicitly labelled. Reported head roles use dotted links only with a unique recorded head. Unlinked grandchildren do not acquire invented intermediate parents. Head-reported partner claims stay visible even with indirect graph connections; conflicting partner IDs are explained, never silently resolved. Household members remain independent of active saved-cohort scope.

Local rendering uses installed Graphviz dot with quoted plain-text DOT labels, escaped URLs and XML parsing. No shell interpolation, remote renderer, new Python dependency or survey-data writes. SVG person links use modern href plus explicit role/tabindex/accessible label and are intercepted by async navigation without document reload. Interactive SVG uses group semantics so links remain accessible. Unknown-generation roster roles do not force a generational rank.

Verification:
- Full real-dataset suite:48 tests PASS in26.859s, including10 new family tests. After explicit SVG accessibility attributes, all10 focused family tests PASS in2.235s. Coverage includes all four waves, residents/everyone views, empty/largest rosters, maternal/paternal identity, deduped marriages, cohabitation/conflicting marital evidence, source conflicts, external/non-resident parents, saved scope, sentinel protection, head roles, link escaping and literal text safety.
- Independent fresh review PASS after fixing father/mother-in-law and uncle/aunt direction. Added regression for both. Reviewer additionally rendered10 unusual households. Follow-up review confirmed preservation of head partner claims in4/407733.
- Browser:4/401818 renders8 people/12 links, married parents with5 children and a grandchild. Eight accessible SVG links; keyboard Enter opens313769 without document reload; return retains wave4/household401818/residents1 and restores diagram.4/412804 correctly distinguishes linked father outside current resident filter from everyone-listed view.4/407986 shows3 dotted grandchild links without invented parents.
- Inspected desktop/mobile screenshots at data/cache/explorer-qa/nids-family-*.png. Mobile document stays390px wide and the960px diagram scrolls inside its352px container. Large household50 roster records and empty-resident snapshots render successfully.
- Compile and navigation JavaScript syntax checks PASS. Final health endpointOK, sample household HTTP176.6ms. Canonical DuckDB unchanged:182,202,368 bytes, mtime2026-11-12 18:27:59 +0200.

| Requirement | Implementation | Evidence | Result |
|---|---|---|---|
| Parent/child structure | Same-wave explicit PID arrows + labelled head roles | Exact real-data links and conflicts tested | PASS |
| Marital relationships | Deduped marriage/cohabitation/partner edges | Source-code classification tests | PASS |
| Every household/view | Household route and family template | Four waves, empty/large/non-resident cases | PASS |
| Consumable navigation | Accessible clickable SVG, source disclosure, mobile scrolling | Actual keyboard/person/return/browser checks | PASS |
| Preserve data and scope | Read-only data; full household independent of saved groups | Scope tests, file stat, full regression suite | PASS |


## Person-anchored household/family history

Status: PASS. User wants to see household structure across waves, alternatively the households a person was in at each wave. Added a dedicated /people/<pid>/households page, entry links from person heading and household roster rows, four-wave association cards, nearby wave controls and selected family diagram with the followed person outlined. Hash navigation keeps family switching near the diagram. Graph is rendered one snapshot at a time.

Data invariants: union exact same-wave roster and canonical link-file associations, deduplicate only identical(wave,hhid), retain source/residency/role independently, compute counts from the full household roster, never apply saved-cohort filters to membership, never carry a household across a gap. Single association may auto-select; multiple associations require explicit choice. Unknown/unassociated HHID selection400, unknown person404. Everyone-listed default includes non-resident anchors; residents-only remains explicit. Availability of household-derived/questionnaire data is independent of roster evidence. Existing household pages/graphs remain available.

Independent review found navigation-context loss in the initial version. Introduced shared validated person_navigation_context for person/history routes; carry domain, cohort baseline/follow-up/state and original source-household/wave/residency through all new controls and Back to person. Family member links retain cohort/domain context and identify the currently selected snapshot as their source. Regression and final review PASS.

Evidence:
- Full real-data suite54 tests PASS in25.250s, including6 new household-history tests. Verify314585's four HHIDs101012/210000/310179/407986 and exact counts;316891's two associations at each wave; roster-only non-resident700015 inwave4;600000 missingwaves1–3; scope independence; no silent ambiguous selection; exact source/cohort/domain round trip; query validation and404.
- Browser person→Households across waves→allfour waves updates the corresponding family without document reload; anchorPID outline2.5px at eachwave. Cohort/domain/source-household context survives wave2 and Back. Original document marker retained.
- Browser316891 wave1 shows2 choices and requiresselection; choosing106744 shows Non-resident explicitly and the followed card.600000 wave1 shows an empty gap with noSVG;wave4 showsHH404400. Mobile documentwidth390 atviewport390. Inspected screenshot evidence under data/cache/explorer-qa/nids-household-history-*.png.
- Selected-history HTTP142ms; compile checks PASS. Canonical DuckDB unchanged:182,202,368bytes,mtime2026-11-12 18:27:59+0200. No dependencies or surveydata changed.

| Requirement | Implementation | Executed proof | Status |
|---|---|---|---|
| Person's households in every wave | Typed HouseholdWave/Association query | KnownIDs, allassociations, source/residency tests | PASS |
| See family at different waves | Wave/HH picker + highlighted family snapshot | Actual four-wave browser journey | PASS |
| Missing/ambiguous associations | Explicit gaps and mandatory HHchoice | Gap, roster-only, multi-HH tests/browser | PASS |
| Preserve context and scope | Validated navigation helper, unscoped membership | Context roundtrip and savedscope tests | PASS |


Final mobile polish: the selected non-resident example had a1,272px-wide graph with the followed card initially off-screen. Added a small family.js initializer and data-focus-person marker to centre that card within its scroll container on initial and async navigation. Actual390px browser:scrollLeft606,card spans117–271 inside container18–372. Inspected refreshed mobile screenshot. No layout/data identity changes; syntax and compile checks PASS.

## Smooth household snapshot transitions

Status: PASS. Present the person-anchored story as “This household in wave X”, with source IDs/residency in a disclosure. Wave buttons and unmodified left/right arrows update in place. `navigation.js` offers same-person household responses to `family.js` before replacing main content. Stable person and relationship metadata lets the chart reuse common card elements, interpolate their screen positions for600ms, update curves, and fade arrivals/departures with green/red outlines. Reduced motion applies immediately. The chart viewport remains fixed; difference counts and a disclosure explain actual displayed changes.

No permanent household identity is created. Gaps and ambiguous associations remain explicit; keyboard navigation remembers each selected wave association. New/removed cards mean newly/no longer displayed, not births/deaths or proven residence moves. Rapid requests use existing cancellation/generation protection; interrupted animations start from the current visual positions. Fetch failure restores the previous summary and retains the current chart.

Evidence:
- Full real-dataset suite56 tests PASS in29.627s, including stable SVG identity metadata and persistent story controls for populated, missing and ambiguous views. JavaScript syntax checks PASS.
- Executed `scripts/verify_household_transitions.js`: actual main/chart/common-person DOM identity retained;314585 wave3→4 adds3 cards/3links and reverse removes3; interrupted reversal cleans ghosts; browser Back/Forward, form-field arrow exclusion,600000 missing-wave handling,316891 ambiguous/remembered selections and reduced motion all PASS. No page errors.
- Mobile390px document remains390px; chart top changes0.27px during wave3→4. Aborted fetch preserves wave4/previous status; next ArrowLeft recovers to wave3. Desktop/mobile screenshots inspected and retained under data/cache/explorer-qa/nids-household-story-*.png.
- Independent review caught focus being restored after animation completion; moved restoration to synchronous DOM adoption so later user focus is never stolen. Final review PASS. Removed overlapping redundant head-role edge labels in this story view; roles remain on person cards, tooltips and source evidence.
- Canonical DuckDB unchanged:182,202,368bytes,mtime2026-11-12 18:27:59.006131901+0200. No dependencies or original survey data changed.

## Next.js frontend / Python backend migration

Authoritative request: use Python backend and Next.js frontend for the existing explorer.
CHANGE: typed JSON views from Python; React views and browser-owned wave selection; same-origin API proxy.
PRESERVE: original survey files and DuckDB, existing data rules, saved PID snapshots, source context, exports, legacy HTML while migrating, compact cards and reduced-motion support.
PROVE: Python API and legacy tests, TypeScript/build, live browser journeys on desktop/mobile, all household waves and ambiguity/gaps, zero wave-change requests after one story load.
Production-file budget: at most 20, excluding tests/configuration. Backend owns app.py/api.py; frontend app, schemas and view files only. No Git repository exists here.

| Unit | Status | Evidence |
|---|---|---|
| Python JSON interface | PASS | Shared route logic;6 API tests and independent contract review |
| Next.js explorer views | PASS | Seven React views; typecheck and production build |
| Acceptance and review | PASS | 62 Python tests;11 browser scenario groups; independent reviews |

### Migration acceptance (2026-11-13)

| Requirement | Implementation | Executed evidence | Status |
|---|---|---|---|
| Python owns data and rules | Shared typed page results in app.py/api.py; JSON Accept negotiation | 62 real-dataset Python tests PASS in43.794s, including6 API tests | PASS |
| Next.js UI for existing explorer | Seven React views, strict schema-derived types, same-origin proxy | All7 real API shapes parsed; `npm --prefix frontend run build` and `run typecheck` PASS | PASS |
| Local household interaction | All wave/association/residency snapshots loaded once; keyed React SVG cards | Browser verified zero ALL network requests on wave buttons/arrows/Back/residency; common card DOM retained | PASS |
| Preserve navigation and evidence | Wave-aware lookup, source/roster selectors, cohort return context, per-snapshot change links | Live ambiguity/gap/roster/cohort/removed-person checks PASS | PASS |
| Preserve interactive workflows | Automatic forms/search suggestions, inline validation recovery, saved cohort cookies and exports | Browser parity/filter/reset/error recovery/activation/reload/clear/CSV checks PASS | PASS |
| Rendered UI and accessibility | Compact gender-icon cards, keyboard controls, reduced motion, scrollable diagrams | Inspected1440px/390px rendered screenshots;390px document remains390px; cards104×57px | PASS |
| Original data preserved | Read-only dataset, existing SQLite format | DuckDB182202368bytes and mtime2026-11-12 18:27:59.006131901+0200 unchanged | PASS |

Final `scripts/verify_next_frontend.js` run:11 scenario groups PASS, no page errors, click-to-chart updates59–73ms for720561 waves2→3→4→2. Initial snapshot loading remains a Python request and Graphviz still computes layouts server-side. All within-story wave and residency selection is browser-local after that response.

Independent backend/contract review PASS. Frontend review found chart-width distortion, stale shell wave, source-context loss, missing change drilldown, stale gap text, submit-only filters, roster-selection drift and validation-error recovery. Fixed and covered in live acceptance. Final removed-node source check also verified prior residency0 retained after Residents-only selection.

Running services: production Next.js127.0.0.1:3000; updated Python API127.0.0.1:8767. Legacy Flask127.0.0.1:8766 retained. Setup/start instructions in README. Original saved cohorts were not rewritten; browser acceptance activated an existing cohort and cleared the cookie afterwards.

## Survey protocol normalization audit

Request: audit all data endpoints; stop resending immutable survey question metadata for every answer.
CHANGE: versioned metadata catalogue; value/reference DTOs; client metadata cache; remove redundant page contexts and graph markup; measure all data endpoints.
PRESERVE: source/wave/module identity, raw values and exact code-label display, graph evidence, scope/cookies, legacy HTML and portable CSV, zero-request wave changes.
Identity finding: source_name is not globally unique (pid appears25times; household-ID fields span9modules). References use wave:module:source_name.
Baseline captured reproducibly by scripts/audit_payloads.py against unchanged running service, saved /tmp/nids-protocol-before.json.

| Unit | Status | Evidence |
|---|---|---|
| Endpoint inventory and compact backend DTOs | PASS | Complete route inventory and before/after metrics |
| Metadata cache and geometry client integration | PASS | Real browser cache and source-value parity checks |
| Regression, transfer and independent review | PASS | 72 Python tests, 11 browser groups, cache proof and review |

### Protocol audit final acceptance

| Requirement | Executed evidence | Status |
|---|---|---|
| Audit every data endpoint | docs/PROTOCOL_AUDIT.md inventories all page/suggestion/mutation/lookup/export/health/metadata/session routes | PASS |
| Answers contain identity/value, not definitions | 15 fixed request measurements; no inline source definitions or SVG in record JSON | PASS |
| Resolve metadata without identity collisions | All8180 definitions roundtrip; compound wave/module/source IDs; 33 sources/581 codebooks shared | PASS |
| Cache stable definitions once | Cold isolated browser: one catalogue across profile/domain/dictionary/search;215261bytes actual gzip;reload0bytes;empty304 | PASS |
| Preserve source answer semantics | Independent Python golden digest of759 source-name/display/raw triples matches rendered cells | PASS |
| Preserve graphs and scientific context | Deduplicated graph/layout/evidence references; explicit missing definitions; actual state-code trajectories tested | PASS |
| Preserve mutable scope freshness | Server session revision +active ID; two-client saved-list mutation test; browser cookies/activation/clear | PASS |
| Preserve interactions and originals | 11 live browser scenario groups;zero requests for waves/residency;byte-identical CSVs;unchanged DuckDB | PASS |
| Final gates | Full Python72tests PASS in57.473s;strict TS/production build PASS;independent review PASS | PASS |

Representative raw response reductions: adult source339515→48570bytes85.7%; household story180976→32763bytes81.9%; ambiguous story626209→140882bytes77.5%; cohort254867→69860bytes72.6%; variable guide20910→2250bytes89.2%. Small two-result field suggestions grow40bytes for qualified references+catalogue version; documented rather than hidden. Whole-catalogue first transfer is215261gzipbytes, then cached.

Verification artifacts: docs/protocol-payloads.json; scripts/audit_payloads.py; scripts/verify_protocol_cache.js; data/cache/explorer-qa/nids-protocol-family-mobile.png. Final services continue Next.js3000/Python8767; legacy HTML8766 retained.
