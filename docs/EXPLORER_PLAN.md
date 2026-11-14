---
last_updated: 2026-11-13
---

# Explorer implementation plan

The explorer has about 3,500 source variables. Today it exposes six fixed overview filters (`Filters` in `explorer/data.py`), 16 hand-picked indicators (`DOMAINS` in `explorer/domains.py`) and one longitudinal state, employment (`EmploymentState` in `explorer/cohorts.py`). This plan replaces those three hard-coded structures with user-editable data, in dependency order.

The spine is one idea: **a concept** (a named, wave-harmonised variable) and **a predicate** (a condition over concepts). Filters, domains, transitions, cohorts, rules and life events are all built from these two.

Each phase is split into PRs of at most 20 production files. Sizes: S ≈ 1 PR, M ≈ 2–3 PRs, L ≈ 4+ PRs. Every phase starts with a design agreement; the open questions listed here are the agenda. Approved exceptions (2026-11-14): P6-1 (24 files counting empty `__init__.py` and deletions), P6-4 (21; every exhaustive match over rule nodes had to handle the new kinds) and P6-8 (21).

## Priority order

| # | Phase | Size | Depends on | Why this position |
|---|---|---|---|---|
| 0 | Quick UX fixes | S–M | — | No structural change; can run in parallel with phase 1's design |
| 1 | Concept layer | L | — | Foundation for everything malleable |
| 2 | Any concept as filter, chart or domain; new app shell | L | 1 | Biggest visible unlock; introduces the predicate AST |
| 3 | Transitions for any concept; person timeline | M | 1 | Generalises the strongest existing view |
| 4 | Cohorts v2 | L | 2 | Dynamic cohorts, set algebra, comparison |
| 5 | Rule language: text syntax and temporal rules | L | 4 | Same AST as phase 2, plus "across waves" |
| 6 | Relational rules, life events, household graph | L | 5 | Household/kinship rules; events as built-in rules |
| 7 | Analysis extras | M each | 1–4 | Search, weights, attrition, data quality; kinship moves to phase 6 |

Phases 3 and 4 can run in parallel once phase 2's predicate AST is fixed.

### Delivery order from 2026-11-13

Phases 3 and 4 interleave with the performance and design audits (`docs/audits/performance-2026-11-13.md`, `docs/audits/design-2026-11-13.md`). Work packages are named by source: `perf-`, `design-`, `P3-`, `P4-`.

1. **Backend and foundations, in parallel:**
   - P3-0 contracts, then P3-A, P3-B and P3-D, then P3-C;
   - P4-1, P4-2, P4-3, then P4-4 and P4-5;
   - perf-WP-A, then perf-WP-B;
   - perf-WP-C;
   - design-WP1, design-WP2a, design-WP2b and design-WP3;
   - perf-WP1.
2. **Pages server-first:** perf-WP2, perf-WP3 and perf-WP4, then perf-WP5.
3. **Pages redesigned:** design-WP4 (shell), design-WP6, design-WP7, design-WP9 and design-WP11.
4. **Phase 3 and 4 frontend:**
   - P3-F1, P3-F2, P3-G and P3-H;
   - P4-6 and P4-7, then P4-8, then P4-9;
   - P3-E (legacy removal) last.
5. **Phases 5–7:** each design is drafted, reviewed and recorded before it is built. Phase 6's kinship and network PRs (P6-1 to P6-3) don't depend on phase 5 and can run alongside it.

---

## Phase 0 — Quick UX fixes

Independent fixes with no new structure.

- Readable, consistent category labels in charts (no `Unemployed_Strict`, consistent capitalisation).
- Percentages beside counts on overview charts.
- Source-field tables: "hide not recorded" on by default; count of hidden rows.
- Remove redundant submit buttons where controls already auto-apply (Apply filters, Use cohort, Sort people, Show people, Show fields). Keep the no-JS fallback if it is still a requirement.
- Replace "Back to cohort" with breadcrumbs that reflect the actual path.
- Fix the "Nominal · Individual" label under household income.
- Saved cohorts: rename and delete.
- Family diagram canvas sized to its content.
- Shrink the overview hero so charts sit above the fold.

**Decided:** a no-JavaScript fallback is not a requirement. Retire the Flask HTML responses, templates and static scripts first, so later phases only build the JSON path. Phase 0 also carries the architecture groundwork in `docs/ARCHITECTURE.md` (file-based routes, import contracts).

## Phase 1 — Concept layer

A concept is a named variable with one meaning across waves.

```
Concept
  key            "marital"
  title          "Marital status"
  entity         person | household
  kind           category | number | money
  per wave       (module, column, code map → harmonised states) or "not collected"
  missing rules  source codes treated as missing; valid range
  provenance     curated | auto (raw variable, not harmonised)
```

- One query service: `values(concept, wave, population)` and `distribution(concept, wave, population)`, compiled to DuckDB SQL.
- Seed curated concepts from what exists: the 16 domain indicators, the overview filter fields (age, gender, employment, outcome, household size, income), plus marital status with its `r_marstt`/`r_mar` split.
- Every raw variable gets an automatic, wave-specific concept, flagged as not harmonised.
- `domains.py` indicators reference concepts instead of `Source` tuples. Regression test: every existing domain card returns identical numbers.

**Decided (2026-11-13):**

- Curated concepts live in `explorer/concepts.toml` in the repo; user concepts go in sqlite from phase 2. One schema and parser for both (`tomllib`, no new dependency).
- Concepts map source codes onto their own named states. Example: marital status uses `a_marstt`/`p_marstt` in waves 1–3 and `best_marstt` in wave 4; divorce and separation are one source code in every wave, so the state is `divorced_separated`.
- Each binding lists sources in priority order (first source with a record wins, as today) and a `group`; values are compared only within a group (adult vs child health stay separate).
- Missing values always carry a reason: not collected, no record, missing code, out of range, unmapped.
- A validator (startup and tests) checks bound columns exist, every non-missing source code is mapped or explicitly dropped, and warns when a column exists in an unbound wave.
- Automatic concepts are generated on demand from `variable_dictionary`, keyed `module.column`, flagged not harmonised, never stored.
- Interface: `concept_relation(concept, wave, population)` returns a SQL relation `(id, wave, value, state, missing_reason, source, group)`. Values are computed on the fly; materialisation is a phase 5 decision.
- Curated concepts are served in the versioned `/metadata` catalogue (see `docs/PROTOCOL_AUDIT.md`).
- `domains.py` loses `Source` and indicator source/range fields; domains become lists of concept keys. `Filters` and `EmploymentState` stay until phases 2 and 3.
- Seed: the 16 current indicators plus age, gender, race, employment, interview outcome, household size and household income (~22). Education keeps its 25 source categories; coarse groups come later as a derived concept.
- A read-only concept catalogue page (sources, code maps, notes, coverage per wave) ships in phase 1 as the review surface for curation.
- PRs: (1) model, loader, validator, TOML for the 16 indicators; (2) query service and `domains.py` migration with an identical-numbers regression test; (3) remaining seed concepts and the catalogue page.

## Phase 2 — Any concept as filter, chart or domain; new app shell

- **Predicate AST (level 1):** `concept op value [@ wave]`, combined with AND. Replaces `Filters`; URLs encode the AST. Existing filter URLs keep working through a translation.
- **Filter chips:** add any concept as a filter from a picker; edit or remove chips.
- **Charts:** user picks which concepts to chart; "split by" another concept (crosstab).
- **Variable guide:** per-wave distribution for each variable; actions "filter by", "chart", "add to domain".
- **Custom domains:** a domain is a named, ordered list of concepts, stored in sqlite. Built-in domains become seed data. The person page's domain tabs include user domains.
- **App shell:** one compact top bar with search; a left sidebar holding the active cohort and its filter chips; content on the right. Replaces the lookup and active-cohort bands.

**Decided (2026-11-13):** the full predicate structure (and/or/not, `in`, `range` with inclusive or exclusive upper bound, `missing` by reason, wave refs `view | {wave} | {var}`, temporal and relational nodes) is fixed now; phase 2 builds `and`, `in`, `range`, `missing` with view or fixed waves. Filters may target a wave other than the viewed wave. Saved views move to phase 4. Three-valued logic: a comparison against a missing value is unknown; and/or/not follow Kleene logic; only true matches; missing values are selected explicitly with `missing`. URLs use readable, repeatable `f=` parameters, ANDed: `f=<concept>:<expr>[@<wave>]` where `<expr>` is `s1,s2` (states), `a..b` (inclusive), `a..<b` (exclusive upper), `..b`, `a..`, `missing` or `missing(r1,r2)`; legacy filter URLs are translated. Ranges display inclusive by default; chart drill-down sets an exclusive upper bound, shown as `<`.

**Open questions:** JSON encoding details. How to filter on a household concept from a person view (any member / the person's link household). Which charts to support at first (bar, histogram, crosstab) and whether views are saved now or in phase 4. Domain editor UX.

## Phase 3 — Transitions for any concept; person timeline

- Generalise `EmploymentState` and `cohort_history` to any categorical concept (numbers via bins, such as income quintiles). Deceased and no-evidence states stay explicit and take precedence, as today.
- The dot diagram takes a concept parameter.
- Add a wave-to-wave transition matrix and a Sankey as alternative views.
- Person page: a timeline grid (concepts as rows, waves as columns, sparklines for numbers) replacing the four summary cards plus single-wave tabs; the domain picker chooses the rows.
- Household page: domain cards for household concepts; a four-wave filmstrip of family diagrams.

**Decided (2026-11-13):** full design in `docs/design/phase3.md`; ADRs 0005–0007.

- A new `trajectories` module follows a cohort across all four waves for any concept. State precedence: no evidence, then deceased (`interview_outcome`), then missing (one state, broken down by reason in counts), then the concept's state or bin. The adapter reports raw observations and the domain applies the order.
- Numbers are binned `fixed` (TOML `buckets`), `baseline` (baseline-wave quintiles for every wave) or `wave` (each wave's own quintiles). The default is `fixed` when buckets exist, else `baseline`.
- At most 8 value states. Larger category concepts keep their 7 most frequent states and fold the rest into Other. Numbers never fold. One state space per request, shared by every view.
- The server sends path counts (distinct four-wave paths and their sizes), never per-person paths. The matrix (any wave pair) and Sankey flows (adjacent waves) are computed server-side. People for any cell, flow, path or ID come from a paged endpoint. Tracing a person highlights their path group.
- The timeline grid belongs to `trajectories`. It replaces the four wave cards and the percentile card grid. The percentile card remains as the detail panel for a selected row and wave. `interview_outcome` and `age` are always shown.
- A new `households` module owns continuity. The filmstrip follows the main line, stepping to the adjacent-wave household with the most shared residents. Family-graph code moves in phase 6, not now.
- Legacy `cohorts.py`, `api.py`, the `/cohort` page payload and `/cohort.csv` (replaced by `/trajectories.csv`) are deleted, with their lint exemptions.
- PRs: 0 contracts (alone, first); then A module, B DuckDB reader, D households and cards, F1 cohort page, F2 dot diagram, G person timeline and H household page in parallel; C API built in parallel and merged after A and B; E legacy removal last. That is ten PRs, larger than the M estimate.

## Phase 4 — Cohorts v2

- AST gains OR, NOT and grouping.
- Two cohort kinds: **dynamic** (stores the predicate, re-evaluated) and **snapshot** (frozen person IDs, as today). Snapshot from a dynamic cohort at any time.
- Set algebra: union, intersection, difference of saved cohorts.
- Edit, duplicate and version cohorts.
- **Compare:** cohort A vs cohort B shown side by side on every chart, card and transition view.
- **Saved views:** a named chart or table spec (concept, waves, chart type, split) that can be applied to any cohort.

**Decided (2026-11-13):** the full design is in `docs/design/phase4.md`, with ADRs 0008–0011.

- **AST:** new nodes `Or` and `Not`; grouping is nesting. In URLs, one `f=` value may use `|` (or), `;` (and), `!` (not) and `( )`. Repeated `f=` values are still ANDed, and every existing `f=` text parses unchanged. Predicates are stored as a JSON document (in the shared fixture's shape) so that phase 5–6 nodes are additive (ADR 0008).
- **Cohort kinds:** dynamic cohorts store `(wave, predicate)`; snapshots store frozen IDs plus their origin. The baseline wave is part of the definition. Today's saved cohorts migrate as snapshots, with a file backup, and the old table is kept as `cohorts_v0` (ADR 0009).
- **Set algebra** (union, intersection, difference) always produces a snapshot, because under Kleene logic `A and not B` is not `A \ B`.
- **Edits and versions:** changing a definition appends a version; renaming does not. URLs reference the current version.
- **Invalid definitions:** a cohort with an invalid stored definition is listed with its issues. Scoped data answers `409 cohort_invalid`, and the page shows a fix panel, never a 400 or the entire dataset.
- **Active cohort:** `cohort=` and `vs=` live in the URL. The cookie and `/session` are removed (ADR 0010).
- **Saved views** are stored page parameters (`c=`, `wave=`), owned by a new `views` module (ADR 0011).
- **Compare** adds a `compare` block with side B on a shared axis taken over A ∪ B. Phase 3's transition endpoints accept the same envelope.
- **Members:** a paginated, compact `/members` endpoint replaces resending the whole cohort per page.
- **Household cohorts** move to phase 6. The schema reserves `entity`.
- **PRs** (nine): P4-1 rules, P4-2 cohorts module and store, P4-3 views, P4-6 OR/NOT chips and P4-7 cohorts pages run in parallel. Then P4-4 cohort API and legacy backend deletion, and P4-5 compare backend. Then P4-8 shell sidebar and legacy frontend deletion, and P4-9 views and compare UI.

## Phase 5 — Rule language: text syntax and temporal rules

- A text syntax that parses to the same AST the chip builder produces; the two stay interchangeable.
- Live count while typing; show the generated SQL; save as a cohort or as a derived concept.
- **Temporal (level 2):** wave variables and ordering, such as `exists waves a < b: marital@a in {married} and marital@b in {divorced, separated}`; `in every wave`, `first/last observed`, `consecutive`.
- **Derived concepts:** expressions over concepts (income per capita, dependency ratio) usable anywhere a concept is.
- Raw SQL as an escape hatch, read-only.

```
cohort employed_teens = person where age in 13..19 and employment = employed @ wave 2
cohort recently_divorced = person where
  exists waves a < b: marital@a in {married, cohabiting} and marital@b in {divorced, separated}
```

**Decided (2026-11-13):** the full design is in `docs/design/phase5.md`, with ADRs 0012–0015. The statement form in the example above (`cohort x = person where …`) is dropped: rules are expressions, and name, kind and wave stay cohort fields.

- **Syntax:** custom and word-based. `f=` is the compact style of the same grammar, so every `f=` text is a valid rule and URLs can carry temporal rules. One parser per language replaces the `f=` expression parser; one shared fixture pins trees, both canonical texts, messages and positions. No comments, no statements (ADR 0012).
- **Storage and names:** rules are stored as JSON documents in dynamic cohorts and derived concepts; a flag concept is the reusable named rule. `define` is reserved for phase 6.
- **Temporal:** `exists`/`every` over up to 3 wave variables with `<`, `<=` and `->` (next wave); `@first`/`@last`; `in every wave`, `in any wave` and `in N consecutive waves` as sugar; `Compare` between two readings or value expressions. Kleene OR/AND over all four waves, so a gap is UNKNOWN and never a change (ADR 0013).
- **Compilation:** the domain grounds quantifiers into And/Or over fixed waves for the existing compiler. Measured: typical temporal rules 70–130 ms, heavy ones 0.26–0.5 s on the full sample. Caps: 32 readings, 256 ground conditions, 5 s for live checks. **No materialised long table** (resolves the open risk below for phase 5).
- **Derived concepts:** formula (with resident-member aggregates for household concepts), flag, recode and bins; kind, unit, entity and waves inferred; a new missing reason `incomplete`. User concepts in sqlite keyed `my.<name>`; curated derived concepts in `concepts.toml`, seeded with `income_per_capita` and `dependency_ratio` (ADR 0014).
- **Raw SQL escape hatch: rejected.** The read-only connection can read and write files and install extensions; raw SQL would also bypass three-valued logic and concepts. "Show SQL" gives a runnable query instead (ADR 0015).
- **Modules:** a new pure `language` module owns the syntax tree, parser, documents, grounding, checks and the reference evaluator, because derived concepts embed predicates and `rules` already imports `concepts`.
- **Editor:** CodeMirror 6; client-side syntax errors and autocomplete; `POST /rules/check` for validation, live count and SQL; saving through `POST /cohorts` and `POST /concepts`.
- **PRs:** P5-0 contracts alone; then P5-1 Python parser, P5-2 TypeScript codec, P5-3 semantics and rules use cases, P5-4 DuckDB compiler, P5-5a derived concepts, P5-5b their adapters, P5-7 rule editor and P5-8 derived concept pages in parallel; then P5-6 API.

## Phase 6 — Relational rules, life events, household graph

- **Relational (level 3):** functions over the household and kinship graph, compiled to SQL over `household_membership`, `household_transitions` and parent/partner IDs: `household@w`, `resident_overlap(h1, h2)`, `moved(a, b)`, `lives_with(relation)`, `mother`, `father`, `partner`.
- **Life events as a built-in rule library:** birth, death, marriage, divorce or separation, household move, job gained or lost, school entry or exit. Each is an editable rule, so users can see and change the definition.
- Event timeline on the person page; event counts per cohort.
- Household continuity network across all four waves (splits and merges), not only adjacent-wave cards.
- Household cohorts (entity = household-wave), moved from phase 4: household-level selection needs a second matcher and member identity, and its useful rules are relational. The `cohort.entity` column is already reserved.
- Cross-household kinship, moved from phase 7 (`docs/design/phase7.md` §6): a "Family elsewhere" panel on the person page listing, per wave, each linked mother, father and partner with their household and residency; and rule building blocks such as "lives apart from mother in wave *w*".

```
define moved(a, b) = resident_overlap(household@a, household@b) < 0.5
cohort divorced_and_moved = recently_divorced where moved(a, b)
```

**Decided (2026-11-13):** the full design is in `docs/design/phase6.md`, with ADRs 0016–0019. The `define` example above is dropped: `define` stays reserved and unbuilt.

- **Relational rules:** relative-qualified readings (`mother.employment_status@2 = employed`, missing reason `no_relative`), `moved(a, b)` and `resident_overlap(household@a, household@b)`, additive on phase 5's tree. `@previous` (concept definitions only) lets a flag concept describe a change since the previous wave. Kleene throughout: no resident household makes `moved` UNKNOWN (ADR 0016).
- **`lives_with` is replaced by relation concepts** `mother_coresidence`, `father_coresidence` and `partner_coresidence` (co-resident, in another household, absent, deceased, no partner), so co-residence also works in charts and trajectories (ADR 0018).
- **"Moved":** the person's household at *b* doesn't continue their household at *a*, where continuation is a mutual best match by shared residents. No threshold; head changes (35% of continuing households) and non-resident roster rows don't count. 8,605 moves between adjacent waves; 70.7% precision against wave 4 self-reported moves, which also shows that whole-household relocations can't be seen (ADR 0017).
- **Multiple households in one wave:** nobody is resident in two households in one wave, so `household@w` is the resident household.
- **Life events:** nine curated flag concepts (birth, death, marriage, separation, moved household, job gained, job lost, school entry, school exit) and a `life_events` domain; read-only, copyable to `my.` concepts. A person event strip, a cohort events table (`GET /distribution/states`) and chips. No `events` module (ADR 0018). A new `currently_enrolled` concept needs `skip_null` for wave 4's split question.
- **Household continuity network:** a household's whole connected component across four waves (largest 21 households), with continuation links, splits and merges, in `households` (ADR 0019).
- **Kinship:** a new `kinship` module with relatives per wave (the "Parents and partner" panel, `GET /people/<pid>/relatives`) and the household family graph moved from `family.py` and `layout.py`, which are deleted (ADR 0019).
- **Household cohorts: deferred again.** A household-wave has no identity across waves, so trajectories and compare have no meaning for them; relation concepts, events and `moved` cover household questions from the person side (ADR 0019).
- **Query cost:** continuation links for all wave pairs 41 ms; a `moved` rule 57–59 ms; a relative's reading 7 ms. No materialised table and no database rebuild.
- **PRs** (eight): P6-1 kinship, P6-2 network backend and P6-3 their frontend start now, in parallel with phase 5's build. After phase 5 merges, P6-4 contracts alone; then P6-5 language (both codecs), P6-6 DuckDB SQL, P6-7 concepts, events and state counts, and P6-8 events frontend in parallel.

## Phase 7 — Analysis extras

- Survey weights toggle with explicit labelling (needs the correct panel/cross-sectional weight per wave).
- Attrition view: who drops out and how they differed at baseline.
- Data-quality flags (education regressing, age jumps, gender changes), written as rules so they are inspectable.
- Cross-household kinship graph (parents and partners living elsewhere).
- Command palette (Cmd-K) over people, households, variables, concepts, cohorts and views.

**Decided (2026-11-13):** the full design is in `docs/design/phase7.md`, with ADRs 0020–0023. None of it depends on phases 5–6, except that phase 5 later replaces the quality flags' evaluator.

- **Order:** command palette, survey weights, attrition view, data-quality flags. The kinship graph moves to phase 6: it is `mother`, `father`, `partner` and `household@w` applied to one person, plus a "Family elsewhere" panel on the person page. In wave 4, 4,922 people have a mother recorded in another household.
- **Command palette:** a new `search` module serves `GET /search` with sectioned results (people, households, cohorts, views, curated concepts, variables) ranked by four match classes. Household IDs resolve their own wave, because each wave's IDs occupy a disjoint range. A native modal dialog with the combobox pattern replaces the shell lookup, `/lookup` and `/lookup/suggestions` (ADR 0023).
- **Survey weights** (`weights=cs|panel`, carried like `cohort`; ADR 0020):
  - Single-wave views use the household post-stratified weight `wgt`, for resident members.
  - Trajectories use the baseline wave's cross-sectional weight, held across waves, so attrition stays visible.
  - Panel weights (`pweight`, waves 2–4) apply only to trajectories from wave 1, using the end wave's weight.
  - Ports return `(n, weight sum)` tallies; the domain computes the statistics, with integer counts unchanged. Axes and bins stay unweighted.
  - Lists, exports, dots and quality counts are never weighted. Refusals are 400 `weights_unavailable` with a reason. There are no standard errors.
- **Attrition:** per later wave, members are retained, attrited, not followed, deceased, no evidence or unrecorded, from `interview_outcome`. "Who drops out" is the attrition rate per baseline state, retained against attrited, built in `trajectories` on phase 4's compare (ADR 0021).
- **Data-quality flags:** education went down (4,055 people), reported gender changed (20) and reported birth year moved by more than a year (68). They are written as phase-5-style rules over new *reported* concepts, because the harmonised `best_*` columns never change. A new `quality` module holds the catalogue and an interim evaluator. Flags show on the person timeline, the overview and a `/quality` page (ADR 0022).
- **PRs** (eleven): P7-0 contracts first. Then S1 and S2 (search), W1, W2 and W4 (weights), A1 and A2 (attrition), and Q1 and Q2 (quality) in parallel. Then W3, the weights API across routes.

## Risks

- **Harmonisation is manual work.** Curating code maps for all 3,500 variables is not feasible. Curate a few dozen high-value concepts; everything else stays an auto concept, clearly flagged as wave-specific.
- **A language nobody uses.** The chip builder ships first (phase 2) and the text syntax compiles to the same AST, so the language adds power without being the only way in.
- **AST churn.** Phases 2 and 4–6 all depend on the predicate AST. Settle its shape fully in phase 2's design, including the temporal and relational extensions, even though they are built later.
- **Performance.** Generic concept queries over wide tables and temporal rules over the full sample may be slow without a materialised long table; decide in phase 1. Phase 5 measured temporal rules and decided against one for now (ADR 0013).
