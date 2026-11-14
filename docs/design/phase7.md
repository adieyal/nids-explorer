---
last_updated: 2026-11-13
status: agreed 2026-11-13 (design agent, autonomous delivery; decisions recorded in ADRs 0020–0023)
---

# Phase 7 design: analysis extras

This is the build contract for phase 7 of `docs/EXPLORER_PLAN.md`. Implementation PRs build in parallel from the contracts here: types, ports, URL parameters, JSON shapes and routes. If a contract has to change, change it in this file first; don't patch it in a running PR.

Read alongside: `docs/ARCHITECTURE.md`, `docs/design/phase3.md` (trajectories, states, the person timeline), `docs/design/phase4.md` (scope, compare, cohorts) and ADRs 0020–0023. Phases 5 and 6 are designed in parallel (ADRs 0012–0019); this design depends on neither, and §4 says what phase 5 replaces later.

## 0. Decisions at a glance

| # | Item | Decision | Record |
|---|---|---|---|
| D1 | Order | Command palette, survey weights, attrition view, data-quality flags. The kinship graph moves to phase 6 | §6 |
| D2 | Weights: which weight | **Cross-sectional** views at wave *w* use the household post-stratified weight `household_wave.wgt` of the person's `person_wave.hhid` in *w*, for residents only; household units use it directly. **Trajectories** use the baseline wave's cross-sectional weight, held per person across all four waves, so attrition and deaths stay visible as states. **Panel** weights (`individual_derived.pweight`, waves 2–4, "w1 to wN") apply only to trajectories followed from wave 1, using the end wave's weight | ADR 0020 |
| D3 | Weights: what is computed where | Ports return `(n, weight sum)` tallies; the domain computes shares, medians, quartiles, positions and matrices with weights acting as frequencies. Integer counts give exactly today's numbers. Bin edges and state spaces stay unweighted | ADR 0020 |
| D4 | Weights: URL and labels | `weights=cs` or `weights=panel`; absent means unweighted. It is carried across pages like `cohort`. Responses carry a `weighting` block; counts become rounded estimates with the unweighted `n` beside them. The chip reads "Weighted (cross-sectional weight, wave 2)" or "Weighted (panel weight w1–w4)" | ADR 0020 |
| D5 | Weights: what isn't weighted | Person lists, members, CSV exports, the dot diagram, concept coverage, data-quality counts and the person timeline cells. A panel weight on a single-wave view, a panel weight with a baseline other than wave 1, and a panel weight on the attrition view are each a 400 `weights_unavailable` with a reason. No standard errors | ADR 0020 |
| D6 | Attrition | Each later wave classifies a cohort's members as **retained**, **attrited**, **not followed**, **deceased**, **no evidence** or **unrecorded** from `interview_outcome`. "Who drops out" compares retained against attrited at the baseline wave, per concept, as an attrition rate per baseline state. It lives in `trajectories`, and reuses `distributions`' compare through a port | ADR 0021 |
| D7 | Data-quality flags | Three flags written as phase-5-style temporal rules: education went down, reported gender changed, reported birth year moved by more than a year. They read *reported* concepts, because the harmonised `best_*` columns never change. A new `quality` module owns the flag catalogue and a built-in evaluator, which phase 5's rule engine replaces. Flags surface on the person timeline, on the overview summary and on a `/quality` page | ADR 0022 |
| D8 | Kinship graph | Folded into phase 6: it is `mother`, `father`, `partner` and `household@w` from phase 6's relational rules. Phase 7 builds nothing for it | §6 |
| D9 | Command palette | One `GET /search` endpoint owned by a new `search` module, with sectioned results and four match classes. Household IDs resolve their own wave, because each wave's IDs occupy a disjoint range. The palette replaces the shell's lookup field, `/lookup` and `/lookup/suggestions` | ADR 0023 |

---

## 1. Command palette (Cmd-K)

### 1.1 What the data allows

- Person IDs are six digits, 301011–799992 (56,375 people).
- Household IDs are six digits and disjoint by wave: W1 101012–175202, W2 210000–221081, W3 300000–310246, W4 400000–415155. So a household ID names its wave, and the palette needs no wave context. Today's lookup searches households only in the viewed wave.
- A six-digit number can be both a person ID and a W3 or W4 household ID. Both groups are shown, each labelled; there is no "choose one" dialogue.
- The variable dictionary has 8,180 wave-specific definitions, which consolidate to one row per `(module, column)`, as the variable guide shows them (design WP9).
- There are about 25 curated concepts. Cohorts and saved views are user data, typically tens of rows.

### 1.2 Module: `search` (new)

A new module, because federated search has its own rules: match classes, tie-breaks, ID detection and group order. Those rules don't belong to any one source module. It writes nothing. The planned `survey` module is not created here; when it is built, its facade can satisfy the `IdIndex` and `VariableIndex` ports instead of the adapters below.

```text
explorer/modules/search/
  __init__.py                 SearchFacade, SearchKind, SearchResults and the item types
  facade.py                   SearchFacade
  domain/
    ranking.py                normalise, words, MatchClass, match_class, best_class
    results.py                SearchKind, the item dataclasses, Group, SearchResults, group_order
  application/
    ports.py                  IdIndex, VariableIndex, ConceptList, CohortList, ViewList
    dtos.py                   PersonEntry, HouseholdEntry, ColumnEntry
    use_cases.py              search
explorer/persistence/duckdb/search/
  __init__.py
  ids.py                      DuckDbIdIndex
  variables.py                DuckDbVariableIndex
explorer/api/search.py        search_routes(search) -> Blueprint
```

**Ranking (`domain/ranking.py`), pure:**

```python
class MatchClass(IntEnum):
    EXACT = 0      # normalised text equals the query
    PREFIX = 1     # text starts with the query
    WORDS = 2      # every query word is a prefix of some word of the text, in any order
    SUBSTRING = 3  # the query occurs in the text

def normalise(text: str) -> str          # casefold, trim, collapse whitespace
def words(text: str) -> tuple[str, ...]  # split the normalised text on any non-alphanumeric run
def match_class(query: str, text: str) -> MatchClass | None
def best_class(query: str, texts: Iterable[str]) -> MatchClass | None   # the best over a candidate's fields
```

- A candidate matches when `best_class` is not None. Its fields are: the curated concept's key and title; the variable's column and label; the cohort's or view's name.
- Sort key: `(class, tie-break, len(primary text), primary text)`. The tie-break is 0 for everything except one case: a concept bound in fewer than four waves gets 1, so complete concepts come first. The primary text is the title or name, or the column for a variable.
- Automatic concepts are not a separate group. Each is a raw variable and appears once, in the variable group, linking to its automatic concept page.

**Groups (`domain/results.py`):**

```python
class SearchKind(StrEnum):
    PERSON = 'person'; HOUSEHOLD = 'household'; COHORT = 'cohort'; VIEW = 'view'
    CONCEPT = 'concept'; VARIABLE = 'variable'

def group_order(query: str) -> tuple[SearchKind, ...]
    # digits only: (PERSON, HOUSEHOLD). Empty: (COHORT, VIEW). Otherwise: (COHORT, VIEW, CONCEPT, VARIABLE)
```

- **IDs:** a query of only digits searches IDs, and nothing else. With fewer than two digits it returns no ID results; with two or more it matches by prefix. Results are in ascending order. Every ID has six digits, so an exact match is always the only result for a six-digit query, and the order needs no extra rule.
- **Text:** at least two characters, except for cohorts and views, which also match one character.
- **Empty query:** the five most recently updated cohorts and the five most recently updated views. The frontend adds its page entries (§1.5).

**Ports (`application/ports.py`):**

```python
class IdIndex(Protocol):
    def people(self, prefix: str, limit: int) -> tuple[PersonEntry, ...]:
        """Up to `limit` people whose pid starts with `prefix`, ascending pid."""
    def households(self, prefix: str, limit: int) -> tuple[HouseholdEntry, ...]:
        """Up to `limit` household snapshots whose hhid starts with `prefix`, ascending hhid (IDs are unique across
        waves)."""

class VariableIndex(Protocol):
    def columns(self) -> tuple[ColumnEntry, ...]:
        """One entry per (module, column) in variable_dictionary: the latest wave's label and the waves it occurs in."""

class ConceptList(Protocol):       # satisfied by ConceptsFacade
    def list_concepts(self) -> tuple[Concept, ...]: ...
    def bound_waves(self, key: str) -> tuple[int, ...]: ...

class CohortList(Protocol):        # satisfied by CohortsFacade
    def list(self) -> tuple[CohortSummary, ...]: ...

class ViewList(Protocol):          # satisfied by ViewsFacade
    def list(self, page: ViewPage | None) -> tuple[View, ...]: ...

# dtos.py (frozen)
PersonEntry(pid: int, gender: str | None, born: int | None, waves: tuple[int, ...])   # gender: concept state key
HouseholdEntry(wave: int, hhid: int, residents: int | None)
ColumnEntry(module: str, column: str, label: str, waves: tuple[int, ...])
```

`DuckDbIdIndex` reads `persons`, `person_wave` (`best_gen` mapped through the `gender` concept's code map by the use case, not the SQL; `best_dob_y` within 1880–2016, else null) and `household_wave.hhsizer`, using `starts_with(pid::VARCHAR, $prefix)` with `LIMIT`. `DuckDbVariableIndex` runs one grouped query over `variable_dictionary`. Both are mechanical.

**Use case and facade:**

```python
class SearchFacade:
    @classmethod
    def from_ports(cls, *, ids: IdIndex, variables: VariableIndex, concepts: ConceptList,
                   cohorts: CohortList, views: ViewList) -> SearchFacade
    def search(self, query: str, kinds: frozenset[SearchKind] | None, limit: int) -> SearchResults
```

- `limit` applies per group (1–50). Each group asks its source for `limit + 1` entries, so it knows whether there are `more`.
- The variable columns and the curated concept list are fixed while the app runs. The facade loads each once, on first use, and `create_app(warm=True)` warms both. Ranking over about 3,500 column entries in Python takes a few milliseconds.
- Cohorts and views are read on every call, because they change.

### 1.3 API

`GET /search?q=<text>&kinds=<k1,k2>&limit=5`

- `q` is trimmed and at most 100 characters; a longer `q` is a 400. `kinds` restricts the groups, in the order `group_order` gives (unknown kind: 400). `limit` is 1–50 (default 5).
- The response carries `Cache-Control: no-store`. Groups with no items are omitted.

```json
{
  "q": "inc",
  "groups": [
    {"kind": "cohort", "more": false, "items": [{"id": "3f2a9c", "name": "Low income households", "kind": "dynamic", "wave": 2}]},
    {"kind": "concept", "more": false, "items": [{"key": "household_income", "title": "Household income", "kind": "money", "entity": "household", "waves": [1, 2, 3, 4]}]},
    {"kind": "variable", "more": true, "items": [{"module": "household_derived", "column": "hhincome", "label": "Household monthly income", "waves": [1, 2, 3, 4]}]}
  ]
}
```

```json
{
  "q": "4018",
  "groups": [
    {"kind": "person", "more": true, "items": [{"pid": 401801, "gender": "female", "born": 1975, "waves": [1, 2, 4]}]},
    {"kind": "household", "more": true, "items": [{"wave": 4, "hhid": 401800, "residents": 5}]}
  ]
}
```

A view item is `{"id", "name", "page", "params": [[k, v]]}`, so the frontend can build the link that applies it (phase 4 §4.4).

**Deleted** (in P7-S2, once the shell no longer calls them): `GET /lookup`, `GET /lookup/suggestions`, `Dataset.suggestions`, `LookupKind`, `Suggestion`, and `suggestionsSchema` in `frontend/lib/api.ts`. `/search/suggestions` stays: the variable guide still uses it.

### 1.4 Frontend: `features/search`

```text
features/search/
  api.ts                     Zod schema for §1.3; searchRequest(q, kinds, limit, signal), a client fetch through /api
  pages.ts                   the page entries (label, path, keywords) and matchPage(query, entry), mirroring the
                             match classes for these few static strings
  links.ts                   hrefFor(item, search): every link carries the scope through withScope (cohort, vs,
                             weights); + links.test.ts
  components/
    CommandPalette.tsx       client: the dialog, combobox and results (+ .module.css)
    SearchTrigger.tsx        client: the top-bar button that opens it (+ .module.css)
  index.ts
```

`features/shell/components/Lookup.tsx` and its CSS are deleted. `Shell.tsx` renders `SearchTrigger` in place of `Lookup`, and its existing Ctrl/Cmd+K handler opens the palette instead of focusing the field.

**Results and links:**

| Group | Item text | Opens |
|---|---|---|
| Pages | label | Overview, Cohorts over time, Attrition, Data checks, Variables, Concepts, Saved cohorts, Saved views |
| Cohorts | name · "dynamic" or "snapshot" · W*n* | `/?cohort=<id>` (makes it the active cohort at its wave) |
| Views | name · page | the view's page with its parameters and `view=<id>` |
| Concepts | title · kind · `WaveRuler` | `/concepts/<key>` |
| Variables | column · label · `WaveRuler` | `/concepts/<module>.<column>` (its automatic concept page) |
| People | "Person 401801" · Female · born 1975 · 3 waves | `/people/<pid>` |
| Households | "Household 401800" · wave 4 · 5 residents | `/households/<wave>/<hhid>` |

Each group shows up to 5 items. When a group has `more`, a final option reads "Show more concepts" (and so on); choosing it refetches that kind alone with `limit=50`. A chip in the input marks the kind filter, and Backspace in the empty input removes it. With an empty query, the palette shows Pages, then recent cohorts and views.

**Keyboard and accessibility** (the WAI-ARIA combobox pattern inside a modal dialog):

- **Opening:** Ctrl/Cmd+K from anywhere, including inside text fields; the handler calls `preventDefault`. "/" opens it when focus is not in an editable element. So does clicking the trigger. The trigger is a `<button>` with `aria-haspopup="dialog"`, `aria-keyshortcuts="Control+K Meta+K"` and the visible hint `⌘K` (`Ctrl K` on other platforms). Ctrl/Cmd+K while the palette is open closes it.
- **The dialog:** a native `<dialog>` opened with `showModal()`, so the background is inert and Escape closes it, with `aria-label="Search"`. On close, focus returns to the element that had it before opening.
- **The input:** `role="combobox"`, `aria-expanded`, `aria-controls` naming the listbox, `aria-autocomplete="list"`, and `aria-activedescendant` naming the active option. Focus stays in the input while the user moves through results.
- **Results:** one `role="listbox"`. Each group is a `role="group"` labelled by its visible heading (`aria-labelledby`), holding `role="option"` items with stable ids and `aria-selected` on the active one. The kind is in the heading text, never only in colour or an icon.
- **Keys:**
  - ↓ and ↑ move through all options across groups, wrapping at either end; the first option is active after each result update.
  - Enter opens the active option; Ctrl/Cmd+Enter opens it in a new tab.
  - Escape closes the palette.
  - Tab moves between the input and the dialog's Close button only.
  - Home and End stay caret keys.
- **Pointer:** hover makes an option active; a click opens it.
- **Status:** a polite live region announces "5 results", "No matches for “xyz”", "Searching…" (only after 300 ms without results) or "Search unavailable: <message>". It is debounced so each keystroke doesn't announce.
- **Requests:** debounced 120 ms; the previous request is aborted.
- **Layout:** below `--bp-sm` the dialog is full-screen. With `prefers-reduced-motion`, there is no open animation. Visible focus uses `--focus`.

### 1.5 Tests

| Layer | Tests |
|---|---|
| search domain | `match_class` for each class, multi-word queries in any order, `_` and `.` as word breaks, case and whitespace normalisation, no match; sort order with the four-wave tie-break; `group_order` for digits, empty and text |
| search application (fake ports) | digits query never touches text sources; fewer than two digits gives no ID results; `more` from `limit + 1`; empty query returns recent cohorts and views only; one-character text matches cohorts and views only; columns and concepts loaded once |
| adapters (real `nids.duckdb`) | `people('3145', 5)` includes 314585, ascending; `households('4018', 5)` all wave 4; a six-digit W3 household ID resolves with `wave = 3`; `columns()` has one entry per `(module, column)` with the right waves for `pid` |
| API | shapes of a digits, a text and an empty query; 400 for a long `q`, an unknown kind and `limit=0` |
| frontend (vitest) | Zod parses `tests/fixtures/phase7/search_text.json` and `search_ids.json`; `hrefFor` for every kind carries `cohort`, `vs` and `weights`; `matchPage`; keyboard behaviour in a jsdom render test (wrapping, Enter, Escape restores focus, `aria-activedescendant` follows the active option) |

---

## 2. Survey weights

### 2.1 What the data holds (checked read-only on 2026-11-13)

| Column | Waves | Who carries it | Sum |
|---|---|---|---|
| `household_wave.wgt` (label "Post stratified weight") | 1–4 | Households with `hh_outcome = 1`: 7,296 / 6,782 / 8,033 / 9,620 | ≈ 14.0 / 13.9 / 15.7 / 17.1 million households |
| the same, read for resident members | 1–4 | 28,226 / 29,373 / 33,078 / 37,979 people | ≈ 49.3 / 50.8 / 53.2 / 55.0 million people, the South African population of each year |
| `person_wave.pweight` ("Panel weights w1 to wN: calibrated, adjusted for attrition and trimmed") | 2–4 | Continuing sample members (`link.csm = 1`) successfully interviewed in that wave: 22,059 / 23,198 / 23,538 | ≈ 45.2 / 47.1 / 48.5 million |
| `household_wave.dwgt`, `dtwgt` (design weights) | 1–4, 1 | — | not used: post-stratified weights supersede them for estimates |

- There is no wave-1 panel weight.
- A panel-weight holder in wave *k* need not have been interviewed in every earlier wave. Of wave 4's holders, 19,891 were interviewed in wave 2 and 21,997 in wave 3.
- Non-residents linked to a weighted household (718 in wave 2) do not carry its weight. Weights belong to resident members.

### 2.2 Which weight applies (ADR 0020)

| View | `weights=cs` | `weights=panel` |
|---|---|---|
| Overview summary, `/distribution` (bars, buckets, crosstab), compare, the percentile card at wave *w* | cross-sectional weight of *w* | 400 `weights_unavailable`: "Panel weights follow the wave-1 population across waves and don't apply to a single-wave view. Use cross-sectional weights." |
| `/trajectories` (wave counts, matrix, Sankey) followed from baseline *b* | cross-sectional weight of *b*, held for each person in every wave | *b* must be 1, else 400: "Panel weights describe the wave-1 population; follow a cohort from wave 1 to use them." The end wave *e* is `to` for the matrix view and 4 otherwise; the weight is `pweight` of *e* |
| `/attrition` | cross-sectional weight of the baseline wave | 400: "Panel weights exist only for people who stayed in the panel, so they can't describe who left. Use cross-sectional weights." |
| Dot diagram (`view=dots`) | not weighted; `dots.paths` stay person counts. The page says "Individuals are sample members; weights apply to Flows and Matrix" | the same |

- **Cross-sectional weight of a person in wave *w*:** the `wgt` of their `person_wave.hhid` in *w*, when `person_wave.is_resident` is true and `wgt > 0`; otherwise none.
- **Household units** (charts where every concept is a household concept, `chart_unit`): the household's `wgt`.
- **Panel weight of a person in wave *e*:** `pweight > 0` in *e*; otherwise none.
- **People without the applicable weight are left out** of every weighted figure, and counted. The response says how many, and why (§2.5). Under panel weights, the end wave's states are always "observed" by construction (only interviewed people carry the weight), and the label says so.

### 2.3 Where the weight comes from: `concepts`

Weights are survey variables with per-wave sources, which is what concepts model. No new module.

- `explorer/concepts.toml` gains two curated concepts, inspectable on the concept pages that the weighting label links to:
  - `household_weight`: household, number, `household_derived.wgt` in waves 1–4, valid range `> 0`. Note: "Post-stratified household weight. People carry it when they are resident in the household."
  - `panel_weight`: person, number, `individual_derived.pweight` in waves 2–4, not collected in wave 1. Note: "Panel weight wN: the wave-1 population followed to wave N, adjusted for attrition."
- `explorer/modules/concepts/domain/weights.py`:

```python
class WeightKind(StrEnum):
    CROSS_SECTIONAL = 'cs'
    PANEL = 'panel'


WEIGHT_CONCEPTS = {WeightKind.CROSS_SECTIONAL: 'household_weight', WeightKind.PANEL: 'panel_weight'}


@dataclass(frozen=True)
class WeightPlan:
    kind: WeightKind
    wave: int  # the wave whose weight is read
    value: ValuePlan  # the weight concept's plan in that wave
    resident_only: bool  # cross-sectional: a person carries the household weight only when resident


@dataclass(frozen=True)
class Tally:
    n: int  # units counted
    weight: float  # their weight sum (equal to n when unweighted)
```

- `ConceptsFacade.weight_plan(kind: WeightKind, wave: int) -> WeightPlan` raises `WeightUnavailable(kind, wave)` when the concept has no source in that wave (panel, wave 1). Each consuming module's domain decides *which* wave applies to its view (§2.2). The `concepts` module only knows which column a kind reads.
- `WeightKind`, `WeightPlan`, `Tally` and `WeightUnavailable` are root exports of `concepts`.

### 2.4 Statistics with weights (ports return aggregates; the domain computes)

**Ports gain weighted variants.** Existing methods are unchanged.

```python
# distributions/application/ports.py
@dataclass(frozen=True)
class WeightedTally:
    tallies: Mapping[tuple[Reading, ...], Tally]
    uncovered: int  # units in scope without the weight


@dataclass(frozen=True)
class WeightedCounts:  # the weighted twin of Counts, for the percentile card
    groups: tuple[WeightedGroup, ...]  # WeightedGroup(group, values: Mapping[float, Tally], unusable: Tally)
    current: ConceptValue | None
    uncovered: int


class ValueCounts(Protocol):
    ...

    def weighted_tally(
        self, plans: tuple[ValuePlan, ...], wave: int, persons: frozenset[int] | None, unit: Entity, weight: WeightPlan
    ) -> WeightedTally: ...
    def weighted_counts(
        self, plan: ValuePlan, persons: frozenset[int] | None, current: int | None, weight: WeightPlan
    ) -> WeightedCounts: ...


# trajectories/application/ports.py
@dataclass(frozen=True)
class WeightedPaths:
    paths: Mapping[tuple[Observation, ...], Tally]
    uncovered: int


class TrajectoryReader(Protocol):
    ...

    def weighted_paths(self, plan: TrajectoryPlan, cohort: Cohort, weight: WeightPlan) -> WeightedPaths: ...
```

The adapter joins the weight relation mechanically: `concepts.values.relation(weight.value)` on `pid` (panel), or on the unit's `person_wave.hhid` in `weight.wave` with `person_wave.is_resident` when `resident_only` (cross-sectional, person unit), or on `hhid` (household unit). A unit with no row, or a weight that is null or `<= 0`, is uncovered. It sums `n` and the weight per group. It decides nothing else.

**Domain formulas.** Weights act as frequencies. Every function below takes `Mapping[float, float]` (an `int` count map is accepted, since `Mapping` is covariant), and for integer counts returns exactly what it returns today. Tests assert that identity.

- **Share** of a bar or cell: its weight sum / the weight sum of the denominator. Row percentages use the row's weight sum. Shares come from unrounded sums.
- **Median:** with *W* the total weight, the smallest value whose cumulative weight exceeds *W*/2. If the cumulative weight equals *W*/2 exactly at a value, the median is the mean of that value and the next.
- **Quantile** (quartiles, `quantile(counts, share)`): the existing linear-interpolation definition, with positions on the cumulative-weight axis: position `(W − 1) · share`, where value *i* occupies `[c(i−1), c(i))`.
- **Percentile position** (`numeric_position`): `100 · (weight below + weight equal / 2) / W`. "Same as you" (`same_percent`) and the category shares use weight sums.
- **Transition matrix, flows and wave counts:** sums of `Tally.weight` over the folded paths. Row percentages come from the weighted row totals.
- **Category folding** (`*other`, phase 3 D3), **quintile edges** and **fixed buckets** come from unweighted counts. So switching weights on never changes the state space, the bins or the axis; only the numbers change. The label says "Quintile edges are sample quintiles".
- **Estimates** sent to the client are weight sums rounded to whole numbers, so existing integer schemas still hold. Each carries the unweighted `n` beside it.

**Use cases** take an optional `weight: WeightKind | None`:

- `distribution`, `crosstab`, `compare_distribution`, `compare_crosstab` and `sample_position` call `weighted_*` when it is set, with `concepts.weight_plan(kind, wave)`. A panel kind raises `WeightsUnavailable` (a new error in `distributions`).
- `build_trajectory(…, weight)` picks the wave by §2.2 and raises `WeightsUnavailable` for panel with a baseline other than 1. `Trajectory` gains `tallies: Mapping[tuple[int, ...], Tally] | None` and `weighting: Weighting | None`. `WaveCounts`, `TransitionMatrix` and `Flow` gain parallel `n` fields; the weighted counts go in the existing fields.
- `Weighting(kind, concept, wave, covered, uncovered, population)` is a frozen DTO in each module's `application/dtos.py`, with the same fields in both. `population` is the rounded total weight of the covered units in scope.

**Decided when W2 started (2026-11-14).**
- `Weighting` lives in each module's **domain** (`trajectories/domain/weighting.py`, and the same in `distributions`), exported from the module root. The domain's `Trajectory` holds one, and the domain may not import `application`.
- The trajectories `ConceptPlans` port gains `weight_plan(kind, wave)`. W2 merges after W1, which adds `ConceptsFacade.weight_plan`; there is no stub.
- `build_trajectory` gains `end: int = 4`, used only to pick the panel weight's wave (§2.2). The API passes `to` for the matrix view.
- The weighted fixtures (`trajectories_*_weighted.json`, `distribution_weighted.json`, `crosstab_weighted.json`) are synthetic: scaled copies of real payloads with a constant weight per state, rounded per cell. Tests assert their `n` exactly and their weights within rounding, from fake paths built to match.

**Decided when W3 started (2026-11-14).**
- **An unweighted response is unchanged.** `weighting` (and every `n` field) is sent only when weighted, except `/attrition`, which has always sent `"weighting": null`. The Zod schemas read an absent `weighting` as null.
- **`/`** puts `weighting` (the people's block) beside `data` in the response, as `compare` sits, and `weighted` in `data.summary`; with `vs`, `compare.b_side` holds side B's `summary.weighted` and `weighting`. The estimates are the weighted totals of the interview outcome and of the household weight, so a household counts when any person of the selection lives in it.
- **`/trajectories` with `weights` and `vs`** is a 400 `weights_unavailable` ("Weights do not apply to a cohort comparison; choose one cohort or no weights."): `compare` takes no weight, and weighting one side only would mislead.
- **Weighted attrition** keeps every estimate as a rounded weight sum plus its `Tally.n`; the rates use the rounded estimates, so each rate is off by no more than the half-person rounding of its two estimates. It adds `missing_n` (`[retained, attrited]`) to each comparison.
- The domain card (`detail.card`) gains `n` and `weighting` when weighted.

### 2.5 API

**Parameter:** `weights=cs|panel`; absent means unweighted. Any other value is a 400 `invalid_request` ("weights must be cs or panel"). `explorer/api/weights.py` has `weight_parameter(request) -> WeightKind | None` and maps `WeightsUnavailable` to 400 `{"error": {"status": 400, "code": "weights_unavailable", "message": "…"}}`. It applies to `/`, `/distribution`, `/trajectories`, `/attrition` and `/people/<pid>/timeline` (the `detail` card). Every other endpoint ignores `weights`, as it ignores any parameter it doesn't read.

**The `weighting` block.** Present (else `null`) on every response the parameter applies to:

```json
"weighting": {"kind": "cs", "concept": "household_weight", "wave": 2, "unit": "person",
              "covered": 29373, "uncovered": 5843, "population": 50771827}
```

**`/distribution`, category, weighted.** Unweighted responses are unchanged.

```json
{
  "concept": "marital_status", "kind": "category", "unit": "person",
  "total": 50771827, "n": 29373,
  "weighting": {"kind": "cs", "concept": "household_weight", "wave": 2, "unit": "person", "covered": 29373, "uncovered": 5843, "population": 50771827},
  "missing": {"missing_code": 120346}, "missing_n": {"missing_code": 81},
  "bars": [
    {"key": "married", "label": "Married", "count": 11234567, "n": 6012, "percent": 22.1, "filters": ["marital_status:married"]},
    {"key": "never_married", "label": "Never married", "count": 30113450, "n": 18240, "percent": 59.4, "filters": ["marital_status:never_married"]}
  ]
}
```

- **Numbers and money:** `buckets[]` gain `n`, and `median` and `quartiles` are weighted.
- **Crosstab:** `cells[][]` gain `n`, plus `row_n`, `column_n` and `n` beside `row_totals`, `column_totals` and `total`.
- **Compare (`vs`):** `b_side` gains the same `n` fields. Both sides use the same weight kind and wave, and the `weighting` block describes side A, with `b_side.weighting` for side B.

**`/` (overview).** `summary` gains `weighted: {"people": int, "households": int} | null`. Those are the population estimates of the selection's covered people and their households, at the viewed wave.

**`/trajectories`, weighted** (abridged; unweighted is unchanged):

```json
{
  "concept": "employment_status", "binning": null, "baseline_wave": 1,
  "size": 49296223, "n": 28226,
  "weighting": {"kind": "cs", "concept": "household_weight", "wave": 1, "unit": "person", "covered": 28226, "uncovered": 2915, "population": 49296223},
  "states": ["…unchanged…"],
  "waves": [{"wave": 2, "counts": [14100200, 9800300, 1200400, 3010100, 11185223], "n": [8012, 5590, 690, 1700, 12234], "missing": {"no_record": 1200400}}],
  "matrix": {"from": 1, "to": 2, "counts": [[…]], "n": [[…]], "row_percent": [[…]]}
}
```

- `view=sankey`: each flow gains a fifth element, `[from_wave, source, target, count, n]`.
- `view=dots`: `dots.paths` stay unweighted person counts. `weighting` is still sent, so the page can label the summary.
- `/trajectories/people` and `/trajectories.csv` ignore `weights`.

**`/people/<pid>/timeline?cell=…&weights=cs`:** the `detail` card's percentile and shares are weighted, at `wave`, and the card payload gains `weighting`.

**Decided after A1 landed (2026-11-13):**

- **W3 owns weighted attrition.** It adds the `weight` argument to the attrition use case and `weights=` to `/attrition` (`cs` allowed; `panel` → 400 `weights_unavailable`). Until W3 lands, `/attrition` ignores `weights=`.
- **Unit names:** every payload uses the existing `"people"` and `"households"`, never `"person"`. W3 aligns the A1 and P7-0 fixtures and the attrition payload.
- **Every estimate carries its unweighted `n`**, including crosstab `missing` and trajectory `waves[].missing` (ADR 0020); W1 and W3 add the missing counts.

### 2.6 Frontend

```text
features/weights/                 UI-only feature
  params.ts                       readWeights(search) -> "cs" | "panel" | null; + params.test.ts
  label.ts                        weightingChip(w), weightingNote(w); + label.test.ts
  components/
    WeightToggle.tsx              client leaf on ui/SegmentedControl: Unweighted | Weighted [| Panel]
    WeightingNote.tsx             server: the chip, the coverage line and a link to the weight concept page
  index.ts
```

- **Scope:** `weights` is carried by every internal link, like `cohort` and `vs`. It goes in `lib/scope.ts` (P4-7 creates the file; `withScope` gains `weights`).
- **Toggle:** on the overview toolbar beside `WaveSwitcher`, on the cohort page toolbar, and on the attrition page.
  - It offers *Unweighted* and *Weighted* (`cs`).
  - On the cohort page with baseline wave 1 it adds *Panel*. With another baseline, *Panel* is disabled, and its description reads "Panel weights need a cohort followed from wave 1".
- **Labels** (`label.ts`, the only place the text is built):
  - chip: "Weighted (cross-sectional weight, wave 2)" or "Weighted (panel weight w1–w4)";
  - note, cross-sectional: "Estimates for the population. 29 373 of 35 216 people carry this weight; the other 5 843 aren't resident in a household that completed the wave 2 interview, and are left out. Point estimates only, without standard errors.";
  - note, panel: "Estimates for the 2008 (wave 1) population still alive and interviewed in wave 4. 21 702 of 31 141 people carry this weight."
- **Numbers:** `ui/format.ts` gains `formatEstimate(n)`: "≈" plus the number rounded to 3 significant figures (`≈50 800 000`). Charts show the share first when weighted. `BarList`, `Heatmap`, the matrix and the wave summary put the unweighted `n` in each row's or cell's accessible label and table view ("22.1% · ≈11 200 000 people · n = 6 012"). Cells with `n < 30` are marked "low n" (an italic value plus text in the accessible label).
- **A carried `weights=panel` on a single-wave page:** the backend answers 400 `weights_unavailable`. The page renders `ErrorState` with the message and two links: *Use cross-sectional weights* (`weights=cs`) and *Show unweighted* (no `weights`). It never switches silently.
- **Zod:** schemas in `features/charts/api.ts`, the trajectory schemas and `features/people/api.ts` gain optional `n`, `missing_n`, `row_n`, `column_n` and `weighting` fields.

### 2.7 Tests

| Layer | Tests |
|---|---|
| concepts | `weight_plan` for both kinds in each wave; panel wave 1 raises; the validator accepts both new concepts |
| distributions domain | every statistic with unit weights equals the integer version, on the existing test inputs; hand-computed weighted median (both the exact-half and the crossing case), quartiles, positions and shares; a zero-weight denominator gives `None` percents |
| distributions application (fake port) | weighted use cases call `weighted_tally` with the plan for the viewed wave; panel raises; the axis is identical with and without weights |
| trajectories | `build_trajectory` picks *b* for `cs`, and `to` or 4 for `panel`; panel with *b* ≠ 1 raises; state space and bins are identical with and without weights; matrix and flows sum to the weighted wave counts |
| adapters (real `nids.duckdb`) | cross-sectional wave-2 person coverage is 29,373 and the weight sum ≈ 50.77 million; non-residents in weighted households are uncovered; wave-1 household-unit sum ≈ 13.96 million; panel wave 4 covers 23,538 |
| API | shapes of the weighted `/distribution` (category, number, crosstab, compare), `/` summary, `/trajectories` (each view) and the timeline detail; the three `weights_unavailable` cases and a bad value |
| frontend | `readWeights`; `label.ts` texts for both kinds; `formatEstimate`; Zod parses `tests/fixtures/phase7/distribution_weighted.json`, `crosstab_weighted.json`, `trajectories_matrix_weighted.json`, `trajectories_sankey_weighted.json`; `withScope` carries `weights` |

---

## 3. Attrition view

### 3.1 Classes (ADR 0021)

For a cohort followed from baseline wave *b*, each member in each later wave *w* is in one class, decided from the phase 3 observation (`evidence`, `deceased`, and the `interview_outcome` state):

| Class | Rule (first that applies) | `interview_outcome` states |
|---|---|---|
| `no_evidence` | no `person_wave` row in *w* | — |
| `deceased` | the phase 3 death states | `household_deceased`, `deceased_this_wave`, `deceased_prior_wave` |
| `retained` | interviewed | `interviewed` |
| `attrited` | alive, in the sample, not interviewed | `refused_not_available`, `household_non_response`, `not_located`, `moved_outside_sa` |
| `not_followed` | left by design (temporary sample members are followed only while they live with a continuing member) | `not_tracked`, `not_co_resident` |
| `unrecorded` | a row, but no outcome | missing |

On real data, the wave-1 baseline (31,141 people) splits like this in wave 4: 22,161 retained, 2,800 attrited, 1,796 not followed, 2,231 deceased and 25 unrecorded; the rest have no evidence. People can come back: 5,309 are attrited in wave 2 but only 4,388 in wave 3. So the classes are per wave, never "ever lost".

**Who drops out** compares, for one wave `at` > *b*, the **retained** against the **attrited** at the baseline wave, for each chosen concept. Deceased, not-followed, no-evidence and unrecorded people are in neither group; their counts are shown, not hidden. For each baseline state or bucket, the view gives both groups' counts and the **attrition rate**, attrited / (retained + attrited), beside the overall rate.

### 3.2 Module placement: `trajectories`

`trajectories` already follows a cohort across waves and owns the observation precedence. The comparison is a phase 4 compare, which `distributions` owns, reached through a port that `DistributionsFacade` satisfies (as `ConceptsFacade` satisfies `ConceptPlans`).

```python
# trajectories/domain/attrition.py
class AttritionClass(StrEnum):
    RETAINED = 'retained'; ATTRITED = 'attrited'; NOT_FOLLOWED = 'not_followed'
    DECEASED = 'deceased'; NO_EVIDENCE = 'no_evidence'; UNRECORDED = 'unrecorded'

CLASS_ORDER = (RETAINED, ATTRITED, NOT_FOLLOWED, DECEASED, NO_EVIDENCE, UNRECORDED)
OUTCOME_CLASSES: Mapping[str, AttritionClass]        # the table above, interview_outcome state -> class
DEFAULT_BASELINE_CONCEPTS = ('age', 'gender', 'race', 'highest_education', 'employment_status', 'household_income')

def attrition_class(observation: Observation) -> AttritionClass
def class_condition(wave: int, cls: AttritionClass) -> WaveCondition     # NO_EVIDENCE and UNRECORDED included

@dataclass(frozen=True)
class AttritionWave:
    wave: int
    counts: tuple[Tally, ...]                     # CLASS_ORDER

@dataclass(frozen=True)
class BaselineRow:
    key: str; label: str
    retained: Tally; attrited: Tally
    rate: float | None                            # 100 * attrited.weight / (retained + attrited).weight

@dataclass(frozen=True)
class BaselineComparison:
    concept: str
    rows: tuple[BaselineRow, ...]                 # the shared axis of the compare, in its order
    missing: tuple[Tally, Tally]                  # (retained, attrited) units missing the concept at baseline
    medians: tuple[float | None, float | None] | None   # numbers only

@dataclass(frozen=True)
class Attrition:
    baseline_wave: int; at: int
    size: Tally
    waves: tuple[AttritionWave, ...]              # every wave after the baseline
    rate: float | None                            # overall, at `at`
    comparisons: tuple[BaselineComparison, ...]

# trajectories/application/ports.py
class BaselineCompare(Protocol):                  # satisfied by DistributionsFacade
    def compare_distribution(self, key: str, wave: int, persons_a: frozenset[int] | None,
                             persons_b: frozenset[int], current: And | None) -> Comparison: ...
```

- **Use case** `attrition(cohort, at, keys, weight=None)`:
  1. One `paths` call for `interview_outcome`, reading the raw observations. It does not build a state space, so the 10 outcome states are never folded.
  2. It classifies each observation with `attrition_class` and sums per wave.
  3. One `members` call each for the retained and the attrited at `at` (`class_condition`, `limit=None`).
  4. For each key, `compare_distribution(key, b, retained, attrited, None)`. The rows come from the comparison's shared axis, and the rates are computed in the domain.
- **Weights:** with `weight = cs`, the use case uses `weighted_paths` and the weighted compare at wave *b*. With `panel`, it raises `WeightsUnavailable` (§2.2).
- **Facade:** `TrajectoriesFacade.from_ports` gains `compare: BaselineCompare`, and `TrajectoriesFacade.attrition(cohort, at, keys, weight)` raises `InvalidTrajectory` for `at <= b`, more than 12 keys or an unknown key.
- **Composition:** `build_trajectories(connection, concepts, distributions)`.

### 3.3 API

`GET /attrition?<cohort parameters>&at=4&a=age&a=gender&weights=cs`

- Cohort parameters as for `/trajectories` (`cohort`, `wave` as the baseline, `f`).
- `at` defaults to 4. A baseline of 4 is a 400: "There is no later wave to follow these people into."
- `a` is repeatable; absent means `DEFAULT_BASELINE_CONCEPTS`.
- It lives in `explorer/api/trajectories.py`, using the same cohort resolution.

```json
{
  "baseline_wave": 1, "at": 4, "size": 31141, "filters": [], "weighting": null,
  "classes": ["retained", "attrited", "not_followed", "deceased", "no_evidence", "unrecorded"],
  "class_filters": {
    "retained": "interview_outcome:interviewed@4",
    "attrited": "interview_outcome:refused_not_available,household_non_response,not_located,moved_outside_sa@4",
    "not_followed": "interview_outcome:not_tracked,not_co_resident@4",
    "deceased": "interview_outcome:household_deceased,deceased_this_wave,deceased_prior_wave@4",
    "no_evidence": null, "unrecorded": null
  },
  "waves": [
    {"wave": 2, "counts": [22524, 5309, 0, 876, 2409, 23]},
    {"wave": 3, "counts": [22959, 4388, 122, 1489, 2009, 174]},
    {"wave": 4, "counts": [22161, 2800, 1796, 2231, 2128, 25]}
  ],
  "rate": 11.2,
  "comparisons": [
    {"concept": "gender", "unit": "person",
     "rows": [{"key": "male", "label": "Male", "retained": 9820, "attrited": 1480, "rate": 13.1},
              {"key": "female", "label": "Female", "retained": 12341, "attrited": 1320, "rate": 9.7}],
     "missing": [0, 0], "medians": null},
    {"concept": "age", "unit": "person",
     "rows": [{"key": "0..<15", "label": "0–14", "retained": 7400, "attrited": 610, "rate": 7.6}],
     "missing": [3, 1], "medians": [22.0, 26.0]}
  ]
}
```

- The numbers above are illustrative. P7-0 commits a consistent fixture (§7).
- `class_filters` holds the `f=` text that selects each class at `at`, for classes a predicate can express. The page links each class to the overview with that filter added to the current scope, where it can be saved as a cohort through the existing flows. `no_evidence` (no record) and `unrecorded` have no predicate and no link; their counts are still shown.
- Weighted: counts become rounded estimates; `waves[].n`, `rows[].n: [retained, attrited]` and `size_n` are added; `weighting` is filled.

### 3.4 Frontend

```text
app/attrition/page.tsx                 Server Component, cohort-scoped (the rail shows)
features/attrition/
  api.ts, params.ts (at, a; + params.test.ts), index.ts
  components/
    AttritionSummary.tsx               server: StackedBars, one row per later wave, in CLASS_ORDER, with Legend;
                                       each expressible class links via class_filters
    WhoDropsOut.tsx                    server: one Panel per concept, a BarList of attrition rate per baseline row
                                       with a reference line at the overall rate, and a "Show table" disclosure
                                       (retained, attrited, rate, n)
    BaselineConcepts.tsx               client leaf: ConceptPicker (features/filters) editing `a`
```

- **Page header:** breadcrumb Overview › Attrition. The h1 is "Who drops out". The description is "People followed from wave *b*: who is still interviewed in wave `at`, and how those who left differed at baseline". The toolbar holds `WaveSwitcher` for `at` (later waves only), `WeightToggle`, and `BaselineConcepts`.
- **Classes:** `retained` uses categorical slot 1. `attrited` uses slot 2, the only emphasised hue. `not_followed` uses slot 4. Deceased and no evidence use the `--deceased` and `--missing` tokens with their hatches (design audit §3.1).
- **Navigation:** the shell gains Attrition under *Explore*, after Cohorts. The cohort page header gains a "Who drops out →" action carrying the scope.

### 3.5 Tests

| Layer | Tests |
|---|---|
| domain | `attrition_class` for every outcome state, missing, no evidence and deceased precedence; `class_condition` round trip (condition, then classify, selects exactly that class); rate with zero denominators |
| application (fake ports) | one `paths` call, two `members` calls and one compare per key; `at <= b`, 13 keys and an unknown key raise; panel raises; weighted path chooses the baseline weight |
| adapter (real) | wave-1 baseline, wave-4 counts equal the table in §3.1; retained plus attrited members equal those classes' counts |
| API | shape; defaults for `at` and `a`; 400 for baseline 4, a bad `at` and `weights=panel` |
| frontend | params round trip; Zod parses `tests/fixtures/phase7/attrition.json` |

---

## 4. Data-quality flags

### 4.1 Grounding: why reported concepts

The harmonised columns are already reconciled by NIDS. On the real data, `best_gen` never changes within a person, `best_dob_y` has one value per person, and the difference in `best_age_yrs` between adjacent waves is always 0–4 years, matching the interview timing. Flags on the curated `gender` and `age` concepts would flag nobody. The inconsistencies live in what each wave's questionnaire *reported*:

| Flag | People flagged (2026-11-13) |
|---|---|
| Education went down (`best_edu`, which is wave-specific; any step down on the rank below) | 4,055, including the README's person 314585 (Grade 1 in wave 1, No schooling later) |
| Reported gender changed (`a_gen`, `c_gen`, `p_gen`) | 20 |
| Reported birth year moved by more than one year (`a_dob_y`, `c_dob_y`, `p_dob_y`) | 68 (46 by more than two years) |

The roster also records gender and birth year (`household_membership.r_gen`, `r_dob_y`: 67 and 447 people with conflicting values), but a person can have several roster rows in one wave, so the roster is not a concept source (phase 1: one record per person and wave). Roster-based checks wait for phase 6's household graph.

### 4.2 The flags as rules (phase 5 style)

Each flag is a temporal rule in the style of the plan's phase 5 examples. The exact syntax is phase 5's to fix; the semantics here are binding.

```text
concept education_rank = rank highest_education:
  no_schooling < grade_r < grade_1 < grade_2 < … < grade_12
  < {certificate_with_matric, diploma_with_matric}
  < {bachelors, bachelors_and_diploma} < honours < higher_degree
  -- unranked (never compared): ntc_1, ntc_2, ntc_3, certificate_without_matric,
  --   diploma_without_matric, other, no_higher_education

flag education_regressed "Education went down" = person where
  exists waves a < b: education_rank@a > education_rank@b

flag reported_gender_changed "Reported gender changed" = person where
  exists waves a < b: reported_gender@a != reported_gender@b

flag birth_year_shifted "Reported birth year moved by more than a year" = person where
  exists waves a < b: abs(reported_birth_year@b - reported_birth_year@a) > 1
```

**Semantics phase 5 must keep:**

- Every pair of waves *a* < *b* is checked, not only adjacent waves. A gap is skipped, never bridged: a person missing in wave 2 is still compared between waves 1 and 3.
- A pair counts only when both readings are values: not missing for any reason, not deceased, not without evidence, and ranked (for the rank rule). Missing readings make the comparison unknown, and unknown is not flagged (ADR 0004).
- A flag's result per person is the set of offending pairs, which the timeline shows.

**New curated concepts** in `concepts.toml`:

- `reported_gender`: person, category `male`/`female`, sources in priority order `adult.a_gen`, `child.c_gen`, `proxy.p_gen`, one group `reported`, waves 1–4.
- `reported_birth_year`: person, number, sources `adult.a_dob_y`, `child.c_dob_y`, `proxy.p_dob_y`, one group, valid range 1880–2016, negative codes missing.

The validator's unmapped-code warnings settle each wave's code map.

### 4.3 Module: `quality` (new)

A new module, because the flag catalogue is its own capability: definitions, titles, the rule texts users read, and where flags surface. It outlives the built-in evaluator. When phase 5's engine can evaluate these rules, `quality` keeps the catalogue and delegates evaluation to `rules` through a port; the built-in evaluator below is then deleted. Putting the catalogue in `rules` now would collide with phase 5's parallel rewrite of that module.

```text
explorer/modules/quality/
  __init__.py, facade.py
  domain/flags.py            Flag, PairTest (RankDecrease | StateDiffers | ValueDiffers), FLAGS, EDUCATION_RANK,
                             offending_pairs
  domain/index.py            FlagIndex (flag key -> pid -> pairs), checked sets, build_index
  application/ports.py       ConceptReadings (satisfied by ConceptsFacade.values)
  application/dtos.py        FlagCount, FlagPage, PersonFlag
  application/use_cases.py   counts, people, person_flags
explorer/api/quality.py      quality_routes(quality, resolve_scope) -> Blueprint
```

```python
@dataclass(frozen=True)
class RankDecrease:  ranks: Mapping[str, int]      # state key -> rank; unlisted states are unranked
@dataclass(frozen=True)
class StateDiffers:  pass
@dataclass(frozen=True)
class ValueDiffers:  tolerance: float              # flags |b - a| > tolerance
type PairTest = RankDecrease | StateDiffers | ValueDiffers

@dataclass(frozen=True)
class Flag:
    key: str; title: str; description: str
    rule: str                    # the §4.2 text, shown verbatim
    concept: str                 # the concept the test reads
    test: PairTest

def offending_pairs(test: PairTest, readings: tuple[ConceptValue | None, ...]) -> tuple[tuple[int, int], ...]
    # readings: one per wave (None: no row). Only value readings are compared (§4.2)

class ConceptReadings(Protocol):
    def values(self, key: str, wave: int, persons: frozenset[int] | None = None) -> tuple[ConceptValue, ...]: ...
```

- `build_index` reads each flag's concept for everyone, in all four waves: 12 `values` calls. It evaluates every person, and records the offending pairs and the "checked" people (two or more comparable readings).
- The facade builds the index once, on first use. The survey and curated concepts are fixed while the app runs, so it is a per-process cache; `create_app(warm=True)` warms it.
- Expected cost: about 600,000 readings, roughly 1–2 s once. The PR measures it and reports it to the performance audit.

```python
class QualityFacade:
    @classmethod
    def from_ports(cls, *, readings: ConceptReadings) -> QualityFacade
    def flags(self) -> tuple[Flag, ...]
    def counts(self, persons: frozenset[int] | None) -> tuple[FlagCount, ...]
        # FlagCount(key, flagged, checked), each intersected with persons (None: everyone)
    def people(self, key: str, persons: frozenset[int] | None, limit: int, offset: int) -> FlagPage
        # FlagPage(total, rows: ((pid, pairs), ...)) ascending pid; UnknownFlag
    def person(self, pid: int) -> tuple[PersonFlag, ...]
        # PersonFlag(key, concept, pairs); only raised flags
```

Flag counts are **counts of people, always unweighted**: they describe records, not the population. The page says so.

### 4.4 API

- **Catalogue:** `/metadata` gains the immutable definitions: `"quality_flags": [{"key": "education_regressed", "title": "Education went down", "description": "…", "rule": "flag education_regressed …", "concept": "highest_education"}]`.
- **`GET /quality?<scope parameters>`:** the scope is the population `/members` uses (cohort members, or everyone, ∩ `f` at `wave`).

```json
{"size": 31141, "flags": [
  {"key": "education_regressed", "flagged": 2210, "checked": 24800},
  {"key": "reported_gender_changed", "flagged": 11, "checked": 23900},
  {"key": "birth_year_shifted", "flagged": 40, "checked": 23900}]}
```

- **`GET /quality/<key>/people?<scope parameters>&page=1`:** 40 per page; an unknown key is a 404.

```json
{"key": "education_regressed", "total": 2210, "page": 1, "pages": 56,
 "people": [[314585, [[1, 2], [1, 3], [1, 4]]], [301877, [[2, 4]]]]}
```

- **`GET /people/<pid>/timeline`** gains `"flags"` (always present; empty when none):

```json
"flags": [{"key": "education_regressed", "concept": "highest_education", "pairs": [[1, 2], [1, 3], [1, 4]],
           "cells": ["grade_1", "no_schooling", "no_schooling", "no_schooling"]}]
```

`cells` uses the timeline's cell encoding (phase 3 §4.5), so the strip can show the values even when the concept is not a row of the selected domain.

### 4.5 Frontend

```text
app/quality/page.tsx                  Server Component, cohort-scoped
features/quality/
  api.ts, index.ts
  components/
    FlagList.tsx                      server: each flag's title, flagged / checked, the rule text in a code block,
                                      and a link to its people
    FlagPeople.tsx                    server: paged DataTable (person link, offending wave pairs) for ?flag=
    QualitySummary.tsx                server: one line for the overview: "Data checks: 2 210 people flagged" -> /quality
    PersonFlags.tsx                   server: the timeline strip, one item per raised flag
```

- **Person timeline:** `PersonTimeline` renders `PersonFlags` above the `WaveGrid`. An item reads "Education went down: Grade 1 (W1) → No schooling (W2, W3, W4) · What this checks". The last part is a `Disclosure` with the rule text.
  - Cells in an offending pair, for a concept that is a row, get a warning marker: a 2 px `--danger` inset outline, and "flagged: education went down" in the cell's accessible label.
  - A flag doesn't hide or change any value; the recorded values stay as recorded (DATA_REVIEW).
- **Overview:** `app/page.tsx` fetches `/quality` in parallel and renders `QualitySummary` under the `StatRow`, inside its own `Suspense`.
- **Navigation:** the shell gains *Data checks* under *Reference*.
- **Not in phase 7:** filtering by a flag, or excluding flagged people. It arrives free when phase 5 makes the flags rules, because a rule can be a filter. Until then the people list links to each person.

### 4.6 Tests

| Layer | Tests |
|---|---|
| domain | `offending_pairs` for each test: adjacent and non-adjacent pairs, a gap bridged only by a direct pair, missing, unranked states, ties (equal ranks are not a decrease), tolerance boundary (exactly 1 year is not flagged); `build_index` checked sets |
| application (fake port) | index built once; `counts` intersects with `persons`; `people` paging and ordering; unknown flag; `person` lists raised flags only |
| integration (real `nids.duckdb`) | person 314585 is flagged `education_regressed` with pairs `[[1, 2], [1, 3], [1, 4]]`; flagged totals for everyone equal §4.1 (4,055, 20, 68), recomputed by a direct SQL query in the test |
| API | `/quality` with and without a cohort; people paging; 404 for an unknown key; timeline `flags`; catalogue `quality_flags` |
| frontend | Zod parses `tests/fixtures/phase7/quality.json`, `quality_people.json` and `timeline_flags.json`; `PersonFlags` text for a pair list |

---

## 5. ARCHITECTURE changes (made by the PRs that create the code)

- The modules table gains:
  - `search`: federated search and ranking over IDs, variables, curated concepts, cohorts and views; writes nothing; phase 7.
  - `quality`: data-quality flag catalogue and its built-in evaluator, until phase 5's engine replaces the evaluator; writes nothing; phase 7.
- `trajectories` gains "attrition classes and the retained-vs-attrited baseline comparison".
- `concepts` gains "survey weight plans".
- import-linter contracts gain `explorer.modules.search` and `explorer.modules.quality` in the "no adapters" source list, plus "internals only through the module root" contracts. Strict ruff and mypy cover them through the existing globs.
- The ADR index lists 0020–0023.

## 6. Kinship graph: folded into phase 6

"Parents and partners living elsewhere" is phase 6's relational layer applied to one person: `mother`, `father`, `partner` and `household@w` over `person_wave.best_mthpid`/`best_fthpid`, the roster's `r_mthpid`, `r_fthpid` and `r_parhpid`, and `household_membership`. Building it in phase 7 would either duplicate the kinship graph that phase 6 moves out of legacy `family.py`, or wait for it anyway.

The data supports it: in wave 4, 23,190 people have a recorded mother, 22,854 of those mothers have a wave-4 record, and 4,922 of them are in a different household. Phase 6's design should include, as acceptance items:

- a "Family elsewhere" panel on the person page: per wave, each linked mother, father and partner with their household (wave and hhid, linking to it) and residency, marked when it differs from the person's;
- the rule building blocks that make "lives apart from mother in wave *w*" a cohort rule.

Phase 7 builds nothing for this item.

## 7. PR split

All PRs stay at or under 20 production files; tests and fixtures do not count. The contract column names the frozen section.

| PR | Scope | Prod files (≈) | Depends on | Runs | Contract |
|---|---|---|---|---|---|
| **P7-0** contracts | `concepts/domain/weights.py` (types only: `WeightKind`, `WeightPlan`, `Tally`), its root exports; fixtures under `tests/fixtures/phase7/`: `search_text.json`, `search_ids.json`, `distribution_weighted.json`, `crosstab_weighted.json`, `trajectories_matrix_weighted.json`, `trajectories_sankey_weighted.json`, `attrition.json`, `quality.json`, `quality_people.json`, `timeline_flags.json`, each complete and internally consistent | 2 | — | first, alone | §1.3, §2.3–2.5, §3.3, §4.4 |
| **P7-S1** search backend | `modules/search/*`, `persistence/duckdb/search/*`, `api/search.py`, registration, composition, import-linter, ARCHITECTURE row, ADR index | 13 | P7-0 | wave 1 | §1.2, §1.3 |
| **P7-S2** command palette | `features/search/*`, `Shell.tsx`, deletion of `Lookup.tsx` and its CSS and `suggestionsSchema`; backend deletion of `/lookup`, `/lookup/suggestions`, `Dataset.suggestions`, `LookupKind`, `Suggestion` | 12 | P7-0 (fixtures); P7-S1 to merge | wave 1 | §1.3, §1.4 |
| **P7-W1** weights: concepts and distributions | the two weight concepts in TOML, `ConceptsFacade.weight_plan`, `WeightUnavailable`; statistics generalised to weights; weighted use cases and facade parameters; `ValueCounts.weighted_tally` and `weighted_counts` and their DuckDB implementation; `WeightsUnavailable` | 12 | P7-0 | wave 1 | §2.3, §2.4 |
| **P7-W2** weights: trajectories | `TrajectoryReader.weighted_paths` and its implementation; `Trajectory.tallies` and `weighting`; weighted matrix, flows and wave counts with `n`; the panel and baseline rules | 8 | P7-0 | wave 1 | §2.2, §2.4 |
| **P7-A1** attrition backend | `trajectories/domain/attrition.py`, `attrition` use case, `BaselineCompare` port, facade method, composition (`distributions` into `build_trajectories`), `/attrition` route (unweighted) | 7 | P7-0 | wave 1 | §3.2, §3.3 |
| **P7-Q1** quality backend | `modules/quality/*`, the two reported concepts in TOML, `api/quality.py`, catalogue `quality_flags`, timeline `flags`, warm-up, composition, import-linter, ARCHITECTURE row | 13 | P7-0 | wave 1 | §4.2–4.4 |
| **P7-W4** weights frontend | `features/weights/*`, `ui/format.ts` `formatEstimate`, `lib/scope.ts` carrying `weights`, Zod additions in charts, trajectories and people, `n` and low-n display in `ChartCard`, the matrix, Sankey and wave summary, the toggle on the overview and cohort toolbars, the `weights_unavailable` panel | 16 | P7-0; P4-7 (`lib/scope.ts`) and P3-F1 (cohort page) merged | wave 1 for the overview part; the cohort-page commit rebases on P3-F1 | §2.5, §2.6 |
| **P7-A2** attrition frontend | `app/attrition/page.tsx`, `features/attrition/*`, shell navigation, the cohort page action | 11 | P7-0 (fixture); P7-A1 to merge | wave 1 | §3.3, §3.4 |
| **P7-Q2** quality frontend | `app/quality/page.tsx`, `features/quality/*`, `PersonTimeline` strip and cell markers, overview `QualitySummary`, shell navigation | 11 | P7-0 (fixture); P7-Q1 to merge | wave 1 | §4.4, §4.5 |
| **P7-W3** weights API | `api/weights.py`; `weights` on `/`, `/distribution`, `/trajectories`, `/attrition` and the timeline detail; `weighting` serialisation; the error mapping; the toggle on the attrition page | 7 | P7-W1, P7-W2, P7-A1 | wave 2 (built in parallel against §2.4's signatures; merged last) | §2.5 |

**Parallelism:**

- After P7-0, nine PRs can run at once: S1, S2, W1, W2, A1, Q1, W4, A2 and Q2. Each frontend PR builds against its fixture; each backend PR against the port signatures above. Respect the user's limit of two agents running tests at the same time.
- File overlaps are small:
  - `composition.py`, `pyproject.toml` (import-linter) and `concepts.toml` (W1, Q1): one function or entry each.
  - `explorer/api/trajectories.py` (A1, then W3).
  - `features/shell` navigation (A2, Q2) and `Shell.tsx` (S2).
  - `PersonTimeline.tsx` (Q2) against `features/people/api.ts` (W4).
  - Land P7-0 first; whichever PR lands second rebases.
- **Integration:** after W3, run the contract check (`scripts/verify_protocol_cache.js`, extended to fetch `/search`, `/attrition`, `/quality` and a weighted `/distribution`) against the live API.

**Models:**

- **Opus:** S1, Q1 and A1 add modules or ports. W1 and W2 change statistics whose integer identity must hold.
- **Sonnet:** S2, W3, W4, A2 and Q2 are specified closely here.
- **Opus review:** S2 (accessibility behaviour) and W4 (it touches every chart).

## 8. Order and dependencies

| # | Item | Value | Effort | Why here | Phase 5–6 dependency |
|---|---|---|---|---|---|
| 1 | Command palette | High: every session; audit F11 (concepts and variables are half the content but unsearchable); replaces a lookup limited to one wave's households | M (2 PRs) | Highest value for its cost; no new statistics | None |
| 2 | Survey weights | High: the only way to make population statements; the docs already promise "explicit cross-sectional or longitudinal weight choice" | L (4 PRs) | Touches every chart, so it goes early, before more views copy unweighted assumptions | None |
| 3 | Attrition view | High for panel analysis; reuses trajectories and compare | M (2 PRs, plus its part of W3) | Cheap once phase 3 and 4 exist; its weighted mode follows W1–W3 | None |
| 4 | Data-quality flags | Medium: few people are affected outside education, but the checks build trust and explain odd timelines | S–M (2 PRs) | Independent; the evaluator is interim | Phase 5 replaces the evaluator and makes flags usable as filters (§4.3) |
| 5 | Kinship graph | Medium | — | Folded into phase 6 (§6) | Entirely phase 6 |

Order is a priority for dispatch when capacity is short. The contracts allow everything except W3 to run at once.

## 9. Risks

- **Weights misread as precision.** There are no standard errors, and NIDS's design (clusters in `link.cluster`, strata) isn't used. Every weighted view says "point estimates only". Design-based variance is a later item.
- **Panel weight semantics.** `pweight` *k* covers continuing sample members interviewed in wave *k*. It is not a balanced panel. Using it for dots or multi-wave paths would overstate what it corrects, which is why dots stay unweighted and panel needs baseline 1 with an explicit end wave. If NIDS documentation for this release says otherwise, change ADR 0020 first.
- **Coverage gaps.** Of the people with a record in a wave, 9% (wave 1) to 28% (wave 4) carry no cross-sectional weight: non-residents, deceased records and members of households that didn't complete the interview. Weighted views drop them, and the note says so in numbers. Readers comparing weighted and unweighted totals must see why they differ.
- **Statistics regressions.** Generalising `median`, `quantile` and `numeric_position` to real weights could shift unweighted results. The integer-identity tests and the existing domain-card golden fixture (`tests/fixtures/domain_cards_golden.json`) guard against that.
- **Quality index cost and memory.** Building the index reads about 600,000 values once per process. Measure it in P7-Q1. If it takes over 2 s, compute the pairs in SQL behind the same port, which is the phase 5 direction anyway.
- **Unmerged dependencies.** W4 needs `lib/scope.ts` (P4-7) and the phase 3 cohort page (P3-F1); A2 and Q2 need the shell navigation as WP4 left it. If they haven't landed, those PRs ship their other parts and hold the dependent commit.
- **Search index staleness.** None while the app runs: the survey is read-only. User concepts (sqlite) would need the concept list reloaded on write; they are not searchable in phase 7.
- **Behaviour changes users will notice:** the lookup field becomes a search button that opens the palette; household IDs open in their own wave rather than the viewed wave; `weights` stays on across pages until turned off.
