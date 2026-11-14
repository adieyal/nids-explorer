---
last_updated: 2026-11-13
---

# Using the local NIDS explorer

Run `uv run python -m explorer` from `~/Development/nids` to start the JSON backend on http://127.0.0.1:8766; the web interface is the Next.js frontend described in the README. The application binds to loopback and opens `data/derived/nids.duckdb` read-only. It does not rebuild or change the datasets.

## Start with a person or a cohort

The overview selects one wave. Filter by age, gender, employment, individual interview outcome, linked household resident count or household income. Filters update the charts and person list automatically. Text and numeric input waits briefly while you type; selectors update immediately. Navigation replaces page content without reloading the document, preserves focus while filtering and supports browser Back/Forward. Select a chart bar to narrow the current selection. Numeric drill-downs intersect the existing range; they do not widen it. Zero-count bars are not links.

The four coverage tiles show the full sample's wave coverage, independently of cohort filters. Current-cohort statistics and charts appear below the filter form. Household charts count distinct link-file households with at least one selected person; their denominators are household counts, not person counts.

Sort the person list by ID, descending age or descending household income. The filtered CSV has the same selection and sort order, includes one row per person in the selected wave, and uses a UTF-8 BOM for spreadsheet compatibility. It exports readable overview fields, not a replacement for the complete source dataset. Missing numeric overview values export as empty cells.

## Follow a fixed cohort across waves

Select a group on the overview and choose **Follow this cohort**, or open **Cohorts over time**. For the example of people employed in wave 1, use `/cohort?wave=1&employment=3`.

Baseline criteria select a fixed set of PIDs once per displayed history. The follow-up query gives every PID an observation slot in all four waves, including before the baseline, including when no person-wave record exists. Employment, age, income and other values in other waves never cause a baseline member to be removed or replaced. Percentages always use the original cohort size.

The person-dot diagram shows every original member at every wave, without sampling. Choose a reference wave to colour each person by their group in that wave; this colour stays with the person across all columns. Dots within each group are arranged by reference colour to make mixing visible. Changing the reference wave changes colours and layout, never membership or counts. Select a dot or autocomplete a member ID to trace their complete path. Transition selectors highlight all people who moved between the chosen groups at adjacent waves, including their earlier and later paths. The aggregate counts are available in a secondary disclosure.

The stacked bars show the original group at each wave. Select a segment, follow-up wave or employment group to inspect the corresponding members. Following a person and changing their wave/domain preserves a return link to the baseline criteria and original follow-up selection. The exact counts are available in a secondary disclosure.

Employment groups use the same derived `empl_stat` field as the overview. Code 3 is employed; codes 1 and 2 are combined as unemployed, with discouraged and strict unemployment counts also reported separately; code 0 is not economically active. Explicit deceased link-file outcomes 6, 8 and 9 are kept separate and take precedence. A missing person-wave row is **No wave evidence**; an existing row without valid employment is **Employment not recorded**. Interview outcomes for the latter group remain available. No state is carried forward and no death is inferred from a gap.

“Employed in wave 4” means employed at that observation, not continuously employed since baseline. This is an unweighted descriptive panel view. Questionnaire/proxy coverage is not fully harmonised across the downloaded releases, and no longitudinal weighting or causal interpretation is applied.

For an unsaved cohort, changing the baseline wave automatically rebuilds its PID set. Changing a follow-up wave or group never does. To change other baseline criteria, use **Edit baseline cohort filters** to return to the overview. All four waves remain visible even when wave 4 defines the cohort. Observation-wave selection and person return links support earlier waves. The reference colour defaults to the baseline wave, and can be changed independently.

**Export full cohort history** downloads the whole original group, with one row per PID-wave slot, raw employment/outcome codes, readable labels and link household ID. It intentionally includes all original members, even if the displayed list is restricted to a follow-up subgroup.

For the 6,003 people employed in wave 1, the exported history has 24,012 slots. Recorded employed counts in waves 2, 3 and 4 are 2,509, 2,747 and 2,752. Combined unemployed counts are 440, 543 and 365. In wave 4, another 1,175 are not economically active, 476 are recorded deceased and 1,235 lack a recorded employment value. These categories sum to the same 6,003; none are silently dropped.

## Save a named cohort

On the overview, set the baseline filters and open **Save this selection as a named cohort**. For unemployed under-25s, select the baseline wave, **Unemployed: strict + discouraged**, and age to **24**. Save a name. Saving retains both the baseline definition and a fixed, deduplicated PID snapshot; later values do not reselect its members. Names are unique without regard to case.

The **Active cohort** selector is available throughout the site. It scopes overview results and exports to available observations for these people, fixes the longitudinal cohort to the saved PID snapshot, and uses the named group for person-domain comparison distributions. Household comparisons use distinct linked households of members in the current wave. Global person lookup, source records and full household rosters remain available for navigation. The comparison caption identifies the active group; ordinary unsaved overview filters do not change domain benchmarks.

Saved groups persist in `data/cohorts.sqlite`, separately from the read-only survey database. The browser remembers the active group for 30 days. **Manage saved cohorts** lists the saved names and definitions. Choose **Entire dataset** to clear the scope. Saving does not rewrite an existing cohort; use a different name for another snapshot.

## Write a rule

**Rules** in the navigation opens the rule editor with the current wave, cohort and filters. Write conditions in words, such as `age in 13..19 and employment_status = employed`, or across waves, such as `exists waves a < b: marital_status@a = married and marital_status@b = divorced_separated` or `employment_status = employed in every wave`. The compact filter syntax (`gender:female;age:13..19`) is accepted too. Ctrl+Space suggests concepts, states, keywords and waves. Syntax errors are underlined as you type. A pause in typing checks the rule and shows how many of the wave's people match, its warnings, and the SQL on request. Once the rule checks, the page URL holds it, so **Open in overview** and links carry it. **Save as cohort** stores it as a dynamic cohort or a snapshot; **Save as concept** stores it as a yes/no concept named `my.<key>`. A filter chip's **Edit as text** uses the same editor. The grammar is in `docs/design/phase5.md` §1.

## Follow a person's history

Open the search palette (the search button, or Ctrl/Cmd+K) or select a person from the cohort. All four waves remain visible, including explicit no-evidence states. Selecting a wave changes the detail cards, source module and roster associations. The cohort's age or employment filters do not suppress the person's other waves.

Variable-guide and source-field searches also offer matching variable-name completions and update results as you type.

Typing an ID in the search palette offers matching people and households. Use arrow keys and Enter, click, or tap a result. Escape closes the palette. People are searched globally, including those without evidence in the selected wave; a household ID names its own wave, and the result opens in that wave. Current cohort filters are preserved when opening a result.

The timeline and compact age/gender context use individual-derived fields. A roster-only person may have no individual-derived age/gender but still have demographic information in the roster. Do not infer age from a roster birth year. For roster-only records with an association, the source inspector defaults to that roster record and states its household scope.

## Six domains, with context

Person pages now lead with a selected domain, rather than a long source-field table. Six tabs organise 16 curated indicators:

- Education: highest qualification and completed tertiary study.
- Family and household: household resident count, marital status and recorded parent links.
- Work: employment status, weekly primary-job hours and monthly job take-home pay.
- Finances: monthly household income, monthly household spending and individual pre-imputation net worth.
- Health and wellbeing: perceived health, first systolic blood-pressure reading and life satisfaction.
- Housing and services: number of rooms, electricity access and main water source.

Finances opens by default. The selected domain stays selected when changing waves. Original source fields remain in a collapsed advanced disclosure; an explicit module or field request opens it automatically. Fields with no recorded value are hidden by default, with a count of how many; untick **Hide fields with no recorded value** to see them, and a field you search for by name is always shown.

Each numeric card shows the recorded value, a graphical percentile marker, sample median and the shares strictly below, equal to and above that value. Percentile is `100 × (strictly below + half of ties) / usable count`. This midpoint convention prevents a common tied value, such as zero, from being presented as higher than everyone else. The comparison includes the current record when it belongs to the comparison group.

Comparisons use the full same-wave source module, not the overview's active cohort filters. Household indicators use one source row per household. Adult and child questionnaire values use their own respondent groups; child perceived health is not compared with adult health responses. Every card identifies its group, usable denominator and excluded source-record count. No survey weights or clinical interpretation are applied.

Missing or inapplicable current values receive no percentile. Indicators absent from a release say so; pre-imputation net worth is available only in the downloaded wave-4 release. Explicit source-labelled missing codes and indicator-specific invalid ranges are excluded. Genuine negative net worth is included. Income/spending comparisons use nominal rand with the indicated imputation policy.

Categorical fields show the share with the same response and a distribution chart highlighting the current response. The four most frequent categories, the current response if outside that group, and any remaining responses are shown. Category codes, such as education qualifications, are never treated as numeric ranks.

Household context uses the link-file household, otherwise a single roster association or an explicitly requested valid roster association. Ambiguous associations are not silently collapsed; a missing household selection is stated. The context label distinguishes a link-file household from a roster association.

Every roster household is retained. Select one to open its members. When a roster field is inspected, the source key is `(wave,hhid,pid)`, with a household selector if the person has multiple associations. No person-wave roster collapse occurs.

The inspector supports individual-derived, adult, child, proxy, administrative and roster modules. Values use their source labels where supplied and show original raw values alongside them. Ordinary numeric values remain numeric, even when a variable also has labels for special missing codes. Expand source details for category codes and the exact downloaded source filename.

Positive numbers in mother/father/partner fields are checked against wave-specific category labels before being interpreted as PIDs. For example, 44 can mean deceased and 77 can mean absent. Only actual person identifiers become links; unindexed identifiers remain explicit text.

## Open a household

A household URL includes both wave and household ID, for example `/households/4/407986`. Residents appear first. Use **Everyone listed** to include non-residents and other statuses. Following a member and returning preserves that roster view, including through person wave changes.

The continuity section includes both incoming and outgoing adjacent-wave snapshots. Each link shows the shared resident count, the origin/destination resident counts and the supporting person IDs. An origin can split into several destinations and several origins can feed one destination. These are resident-overlap links, not verified address histories or permanent household identities. Gaps are not bridged; use person histories to see reappearances.

Use **Inspect roster** beside a household member to examine that specific source record. Household-derived and household-questionnaire source fields are available below the household's continuity section.

## Interpretation rules

- All charts describe the unweighted downloaded sample. No population estimates or survey-design inference are implemented.
- Income is nominal monthly household income with full imputations. The policy is stated on charts and detail pages. It is not personal income or inflation-adjusted income.
- Missing derived age, gender, employment and household values remain explicit. Negative non-response codes do not become zero. Category-specific sentinel values remain descriptive.
- Interview outcomes are separate from household roster residency. Roster-only, refusal, not tracked, death and no wave evidence are not interchangeable.
- Readable outcome summaries use wave-neutral names. The source link dictionary contains a historical wave-1 label erroneously referring to wave 4; its exact original wording remains visible in the variable guide.
- Same-named questionnaire fields are not automatically certified as equivalent across waves. The guide can search names, descriptions and category labels to support careful comparisons.

## Local implementation

`explorer/data.py` owns typed cohort criteria and read-only queries. `explorer/modules/cohorts` freezes baseline membership, and `explorer/modules/trajectories` classifies later observations. `explorer/domains.py` defines the curated indicators, source selection and comparison calculations. `explorer/app.py` owns input validation, JSON routes and CSV responses. Query strings retain the selected wave and cohort criteria; URLs can be bookmarked.

The runtime options are `--port` and `--workers` (default 4). The server is gunicorn: `--workers` processes, each with two threads, so a page's concurrent requests run in parallel rather than queueing on one Python process. `--workers 1` runs the single-process Flask server instead. Each worker builds its own app after the fork, with its own read-only DuckDB connections and warmed caches (the server answers about 8 s after start and holds about 240 MB, growing to about 330 MB as its bounded caches fill). The user store is migrated once, in a separate process, before the workers start. Every cache that depends on the user store is keyed on what each request reads from sqlite (the cohort version, the concept revision), so a write in one worker is seen by the next request to any other. Stop the server with Ctrl-C. Data preparation remains in the existing scripts and runs separately.

## Verification

Run `uv run python -m unittest discover -s tests -v`. The integration suite uses the actual consolidated database, without mocks or data mutation. It covers person timelines, multiple memberships, household splits/merges, parent/partner sentinel values, source numeric and missing values, range drill-downs, chart denominators, export parity/order, errors, return navigation, triple-key roster inspection and category-label search.

The suite also covers autocomplete and domain cards: independent SQL comparison of income ranks/medians and category frequencies, tie handling, missing and uncollected indicators, negative net worth, child comparison groups, all six domains in all four releases, and benchmark independence from overview filters. Independent review confirmed all 16 indicator mappings and denominator/rank calculations.

The cohort tests cover fixed baseline membership under age/income/employment filters, unchanged denominators, explicit missing slots, death and unknown-state classifications, exact observed counts, full history CSV and return navigation. Independent SQL and review also checked six other baseline selections. An actual browser download contained exactly the same 6,003 independently selected PIDs in every wave and all 24,012 slots. Desktop/mobile cohort views, subgroup drill-down, wave/domain/person return and empty/final-wave cases were rendered and exercised. Evidence is under `data/cache/explorer-qa/nids-cohort-*`.

Browser checks passed autocomplete keyboard/pointer/touch selection, request cancellation, failure fallback, desktop/mobile display, six-domain navigation, percentile/category graphics, raw disclosure, domain preservation through wave changes and original member-return navigation. All six domain pages fit a 390px viewport. Domain screenshots are retained with the existing QA evidence.

Browser verification exercised person → household → member → return, a four-destination household split, non-resident return context through a wave change, partial-range drill-down, sorting, an actual CSV download, variable/code search, raw source values and roster-only source inspection. The downloaded 4,202-row CSV matched an independent SQL selection and descending-age order.

Rendered pages were inspected at 1440×1000 and 390×844. Overview, person, household and guide pages had no horizontal page overflow at 390 pixels; wide source tables scroll inside their containers. Browser screenshots and the downloaded CSV are retained under `data/cache/explorer-qa/`.

The application is a local research tool. Weighted inference, inflation adjustment, full questionnaire harmonisation, new survey waves and legacy Refine crosswalks remain separate analytical work.


The real-dataset tests include saved snapshot persistence, duplicate names, scoped exports and unique-household comparison populations, unchanged saved membership under new filters, actual PID transitions and text suggestions. Browser checks additionally cover automatic filtering without document reload, focus retention, guide/source autocomplete, pending navigation cancellation, invalid-input recovery, saved cohort persistence and reference-wave colour totals across all 31,141 baseline people. Desktop/mobile mixing screenshots are in `data/cache/explorer-qa/nids-mixing-*.png`.


## Pagination performance

Overview summaries aggregate age and household buckets together and read raw values without expanding every record's label joins. Only the displayed person rows receive labels. One idle read-only database connection retains the catalog cache; analysis requests still have separate connections and temporary cohort tables.

The four most recently used fixed histories are cached per application, keyed by the complete baseline filters and saved PID snapshot. Caches clear on server restart. Stop/restart the explorer when rebuilding or replacing its survey database.

Measure the running server with `uv run python scripts/benchmark_explorer.py`. It reports initial page loads separately from three pagination requests per overview/cohort and fails if either pagination median exceeds 400ms. On the local verification run, HTTP medians were 106ms for overview and 15ms for cohort pagination. Browser click-to-content timings were approximately 200ms and 75–95ms respectively. The initial full 31,141-person cohort/diagram still took about 2 seconds; this benchmark does not claim that first-load cost is fixed.


Reference-colour changes run entirely in the browser. The renderer indexes members once and places every person in a linear pass. It paints small antialiased circle masks into a dot bitmap and retains one bitmap for each reference wave. Highlighted groups use their own opacity layer, and selected-person paths/dots remain interactive. No people are sampled or combined. The browser harness `scripts/benchmark_trajectories.js` now measures painting by forcing pending canvas work to complete, followed by two animation frames; timing the JavaScript handler alone missed a substantial deferred-rasterisation cost. It checks zero requests, a cached paint median under75ms and first/reference paints under200ms on the42,736-person wave3 cohort. Run its contents through the Playwright code tool. First and repeated reference visits are reported separately. Individual path strokes for large highlighted groups can still add work.


Single-person dot clicks reuse the cached ordinary dot bitmap at reduced opacity, then draw only the selected path and four enlarged dots. They do not build a fresh all-person bitmap. Canvas clicks compensate for details appearing above the plot so that the clicked points stay at the same screen position. Run `scripts/benchmark_person_selection.js` through the Playwright code tool to check four distinct people, forced-paint timing below50ms, no bitmap uploads, no requests and no diagram movement. Invalid-ID recovery and reset/group/reference interactions remain supported.


The diagram no longer draws grey aggregate connector curves. Select a transition or person to show actual individual paths. Group paths use65% opacity and1.2px strokes; each path retains the person's selected reference-wave colour throughout the timeline, matching their dots. The whole-cohort count labels are drawn above the paths for legibility. Line width is no longer described as a count encoding.


When a person or transition is selected, other dots remain visible at50% opacity. Hovering a dot subtly darkens it and displays its PID, actual observation wave and employment group. Clicking selects the same person. Hover uses a separate transparent canvas and regular-grid hit lookup, so it does not redraw the base chart or rebuild dot bitmaps. Leaving the chart, scrolling, pressing Escape or changing the view dismisses the tooltip. The tooltip stays within the viewport on horizontally scrolled mobile layouts; touch taps and exact-ID lookup remain available.

`scripts/benchmark_trajectory_hover.js` exercises200 pointer movements, requiring immediate feedback inside every pointer event, no scheduled animation frames, no base redraw/bitmap upload and event p95 below8ms. Repeated moves within the same dot do not repaint. It also checks tooltip/click agreement. The small hover mark and tooltip snap to the dot rather than following the cursor, and only the previous marker bounds are cleared.


## Household family diagrams

Every household snapshot now has a **Family structure** section above its roster. Mother→child arrows are green, father→child arrows blue, marriages solid purple, cohabiting partnerships dashed purple, and spouse/partner claims with uncertain marital classification dashed brown. Click or keyboard-focus a person card to open their history; the household wave and residents/everyone context is preserved in the return link. Diagrams scroll horizontally on phones and large households.

The graph combines the same-wave roster's `r_mthpid`, `r_fthpid`, `r_parhpid` with individual-derived `best_mthpid` and `best_fthpid`. Matching parent claims merge; different IDs remain separate with an explicit note. Partner-ID pairs are deduplicated across reciprocal reports. Formal marriage and cohabitation are classified from same-wave marital evidence (`r_marstt` in waves1–3, `r_mar` in wave4, derived status as fallback). Differing marital statuses remain generic partner links with a note. Shared children never establish a couple by themselves.

Dotted links show explicit `r_relhead` claims where needed to connect otherwise unlinked relatives, such as grandchildren without parent IDs. A uniquely recorded resident head is required. Head-reported spouse/partner claims remain visible even when the people connect indirectly; conflicting partner-ID claims are explained separately. These links do not invent an intermediate mother/father. Non-family or otherwise unknown-generation roles do not force a generational rank.

Only the selected roster view's members initiate links. A referenced parent/partner outside that view still appears as a dashed boundary card, labelled either roster-listed outside the filter or outside the household roster. These cards do not imply residency. External family members are not recursively expanded. Saved-cohort scope does not remove other household members. Unknown, absent and deceased codes never create anonymous or fictitious relatives. Original codes and source fields are available in **Relationship evidence and unlinked records**.

Examples: wave4 household401818 has a married couple, five identified children and a grandchild; household407986 has head-reported grandchild links without known parent IDs; household412804 shows a non-resident linked father. Construction is in the `explorer/modules/kinship` module, rendered locally through the system Graphviz `dot` executable (required on PATH). Survey data stays read-only.


## A person's households across waves

Open **Households across waves** from a person's heading or a household roster row. The four wave cards list every same-wave roster or link-file household for that PID, with source, residency, relationship to head and actual roster/resident counts. Each association is keyed by both wave and household ID; no permanent household identity is inferred.

Select a household or use the wave controls above the family diagram. A single association is selected automatically; multiple associations require a choice rather than silently taking the first or treating the link-file ID as proof of residence. The selected family graph outlines the followed person in green. **Open full household** opens the complete snapshot. Family roster controls default to everyone listed, allowing a non-resident followed person to remain visible; residents-only is still available with an explicit note when the person is not recorded as a resident.

Missing early waves stay empty. Roster-only and non-resident associations remain available. A household-source record's availability is tracked separately; available roster evidence may still be inspected. Active saved cohorts do not suppress any of a person's household associations. Domain, cohort-history selection and original source-household return context survive this view, wave changes and Back to person. The snapshot family is rendered one at a time to keep switching responsive.

Example person314585 links to households101012,210000,310179 and407986 in waves1–4 respectively. Person316891 has two distinct roster associations in every wave; the resident/link-file and non-resident/roster-only choices remain distinct. The implementation is Dataset.household_history plus the person_households route and person_households.html.


On wide diagrams, the person-centred view scrolls horizontally to keep the followed card visible; ordinary household diagrams retain their usual layout.

### Changing the household snapshot

The person-anchored view presents **This household in wave X**, with the recorded household ID available separately. Use the wave buttons or unmodified **← / →** keys. Keys inside form fields retain their editing behavior. Household IDs remain wave-specific: the story follows the selected person's recorded associations, not an inferred permanent household identity. If a wave has multiple associations, choose one; keyboard navigation remembers that choice for the current person's session. Missing waves stay empty.

Wave changes retain the actual chart container and common person-card elements. Cards move over 600ms, newly shown people fade in with green borders, and people no longer shown fade out with red outlines. Relationship lines move with the cards. Reduced-motion preferences show the result immediately. A summary and expandable **See what changed** list identify newly shown/removed people, updated records and added/removed links. These are differences between displayed records, not inferred births, deaths, moves or new relationships. Requests can be interrupted by further wave changes; stale responses cannot overwrite the newest selection. A failed request preserves the current chart.

Verification: `scripts/verify_household_transitions.js` is a Playwright browser function covering retained DOM identity, exact differences, interrupted animation, browser history, input-key exclusion, missing/ambiguous associations, remembered choices and reduced motion. Additional browser checks verified failed-request recovery and a 390px mobile viewport with no page overflow and less than 1px chart displacement during a wave change. Screenshots are in `data/cache/explorer-qa/nids-household-story-*.png`.
