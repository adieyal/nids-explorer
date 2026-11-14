---
last_updated: 2026-11-13
status: agreed 2026-11-13 (autonomous delivery; decisions recorded in ADRs 0005–0007)
---

# Phase 3 design: transitions for any concept; person timeline

This is the build contract for phase 3 (`docs/EXPLORER_PLAN.md`). Implementation agents build from it in parallel; anything not specified here follows `docs/ARCHITECTURE.md` and the sibling modules (`concepts`, `distributions`, `rules`, `domains`).

## 1. Decisions

| # | Decision | Record |
|---|---|---|
| D1 | A new `trajectories` module follows a cohort across all four waves for any concept. A person-wave's state is, in order of precedence: **no evidence** (no `person_wave` row), **deceased** (`interview_outcome` in `household_deceased`, `deceased_this_wave`, `deceased_prior_wave`), **missing** (any missing reason, one state), else the concept's state or bin. The adapter reports raw observations; the domain applies the precedence. | ADR 0005 |
| D2 | Numbers are binned three ways: `fixed` (the concept's TOML `buckets`), `baseline` (quintiles of the cohort's baseline-wave values, applied to every wave) and `wave` (quintiles of each wave's values). Default: `fixed` when the concept has buckets, else `baseline`. | ADR 0005 |
| D3 | At most **8 value states**. A category concept with more keeps its 7 most frequent states (summed over the four waves, ties in concept order) and folds the rest into one **Other** state. Numbers never fold; fixed binning is rejected when it would give more than 8 bins. States with no one in any wave are dropped. Every view of one request shares the same state space. | ADR 0005 |
| D4 | The server sends **path counts** (distinct four-wave state paths with their sizes), never one path per person. The dot diagram, matrix and Sankey are all computed from them; the matrix and flows server-side. A person list for any selection (cell, flow, path, person ID) is a separate paged endpoint. | ADR 0006 |
| D5 | Synthetic state keys carry a `*` prefix (`*other`, `*missing`, `*deceased`, `*no_evidence`) because curated concepts already use `other` as a state key. Bin keys are range text (`2000..<5000`, `20000..`, `..<0`) in `fixed` and `baseline` mode and `q1`–`q5` in `wave` mode. | ADR 0005 |
| D6 | The person timeline belongs to `trajectories` (a person is a cohort of one; it shares the precedence rule and the adapter). It **replaces** the four wave cards and the domain card grid. The percentile card stays, as the detail panel for one selected row at the selected wave. `interview_outcome` and `age` are always the first two rows. | ADR 0007 |
| D7 | A new `households` module owns household **continuity**: the four-wave "main line" through a household, stepping to the adjacent-wave household that shares the most residents (ties: lower `hhid`). Splits and merges stay for phase 6. Family-graph code (`family.py`, `layout.py`) is reused unchanged and moves in phase 6, which rewrites the household graph anyway. | ADR 0007 |
| D8 | Household domain cards reuse the `domains` card use case for the household concepts in a domain. | — |
| D9 | New routes that use only module facades go in an `explorer/api/` package (a Flask blueprint per capability). Routes that still need legacy code (`Dataset`, family graphs, `protocol` card serializers) stay in `app.py`. The legacy `explorer/api.py` is deleted to make room. | — |
| D10 | The cohort page stays at `/cohort` and becomes a Server Component page. The trajectory concept is `t=<concept>[:bins=<mode>]`, in the style of the `c=` chart codec. | — |
| D11 | The default view is `sankey`, labelled **Flows**: per-wave stacked bars joined by flows between adjacent waves, flow width proportional to people (design audit §3.4). The tabs are **Flows / Matrix / Individuals**; Individuals is `view=dots`, drawn only up to a cohort size where every dot stays at least 3 px (5,000 people), always fitting the panel width; above that the page says so and offers the other views. Overrides §4.1's earlier `dots` default. | decided 2026-11-13 |

## 2. Backend: the `trajectories` module

```text
explorer/modules/trajectories/
  __init__.py                 root exports (everything listed below that other packages use)
  facade.py                   TrajectoriesFacade
  domain/
    observations.py           Status, Observation, WavePlan, TrajectoryPlan, Cohort, WaveCondition, Selection
    binning.py                Binning, default_binning, quantile_edges, bin_edges
    states.py                 StateKind, TrajectoryState, StateSpace, state_space, classify
    trajectory.py             Trajectory, WaveCounts, TransitionMatrix, Flow, trajectory, matrix, flows
    timeline.py               TimelineCell, TimelineRow, PersonTimeline, person_timeline
  application/
    ports.py                  TrajectoryReader, ConceptPlans
    dtos.py                   MemberPage, PersonMarks
    errors.py                 InvalidTrajectory, PersonNotFound
    use_cases.py              build_trajectory, select_members, export_members, timeline
```

### 2.1 Domain types (`domain/observations.py`)

All dataclasses are `frozen=True`.

```python
DEATH_CONCEPT = 'interview_outcome'
DEATH_STATES = frozenset({'household_deceased', 'deceased_this_wave', 'deceased_prior_wave'})
WAVES = (1, 2, 3, 4)
MAX_VALUE_STATES = 8


@dataclass(frozen=True)
class Observation:
    """What the adapter saw for one person in one wave, before any state is assigned.

    `evidence`: the person has a `person_wave` row in the wave. `deceased`: the wave's death plan reads one of the
    plan's death states. Exactly one of `state`, `bin`, `value`, `missing` is set: a category's state, a binned
    number's bin index (how many edges are <= the value), an unbinned number's value, or the missing reason
    (`NO_RECORD` when the person, or for a household concept their `person_wave` household, has no row in the
    concept relation; `NOT_COLLECTED` when the wave's plan has no sources)."""

    evidence: bool
    deceased: bool
    state: str | None = None
    bin: int | None = None
    value: float | None = None
    missing: MissingReason | None = None


@dataclass(frozen=True)
class WavePlan:
    wave: int
    value: ValuePlan  # the concept in this wave (no sources: not collected)
    death: ValuePlan  # DEATH_CONCEPT in this wave
    edges: tuple[float, ...] | None  # numbers only: ascending lower bin edges; None reads raw values


@dataclass(frozen=True)
class TrajectoryPlan:
    concept: str
    waves: tuple[WavePlan, ...]  # one per wave in WAVES, in order
    death_states: frozenset[str]


@dataclass(frozen=True)
class Cohort:
    """The people followed: those with a `person_wave` row in `baseline_wave`, restricted to `persons`.
    `baseline_wave` None drops the evidence requirement (the timeline's cohort of one); then `persons` is required."""

    baseline_wave: int | None
    persons: frozenset[int] | None


@dataclass(frozen=True)
class WaveCondition:
    """People whose observation in `wave` matches: each field None means any. `readings` holds `('state', key)`,
    `('bin', index)` or `('missing', reason)` pairs; a match needs one of them."""

    wave: int
    evidence: bool | None
    deceased: bool | None
    readings: frozenset[tuple[str, str | int]] | None


@dataclass(frozen=True)
class Selection:
    conditions: tuple[WaveCondition, ...]  # ANDed; empty selects the whole cohort
    pid: int | None = None  # restricts to one person when set
```

`Observation` and `WaveCondition` are the only shapes that cross the port. Precedence lives in `states.classify` (Python), and `states.condition` turns a state back into a `WaveCondition`:

| State | Classify (observation → state) | Condition (state → SQL filter) |
|---|---|---|
| `*no_evidence` | `not evidence` | `evidence=False` |
| `*deceased` | `evidence and deceased` | `evidence=True, deceased=True` |
| `*missing` | `evidence and not deceased and missing` | `evidence=True, deceased=False, readings={('missing', r) for every reason}` |
| value state | `evidence and not deceased` and the state or bin maps to it | `evidence=True, deceased=False, readings={('state', k)}` or `{('bin', i)}` |
| `*other` | as a value state, for any folded state | `readings` = every folded state |

### 2.2 Binning (`domain/binning.py`)

```python
class Binning(StrEnum):
    FIXED = 'fixed'; BASELINE = 'baseline'; WAVE = 'wave'

def default_binning(concept: Concept) -> Binning | None   # None for a category
def quantile_edges(values: Mapping[float, int], groups: int = 5) -> tuple[float, ...]
def bin_edges(concept, binning, values_by_wave, baseline_wave) -> dict[int, tuple[float, ...]]  # edges per wave
```

- `fixed`: every wave uses `concept.buckets`. Bins are [e0, e1), …, [en, ∞), plus an open bin below e0 that is dropped when empty. More than 7 edges raises `InvalidTrajectory`. A concept without buckets raises `InvalidTrajectory` ("choose baseline or wave quintiles").
- Quintile edges: the first edge is the smallest observed value; edge *k* (k = 1…4) is the smallest observed value above the nearest-rank percentile 20·k (`distributions.percentile`). Ties make groups unequal; that is reported, not hidden.
- `baseline`: the baseline wave's edges, deduplicated, used for every wave. Later values below the first edge fall in the open bin below it.
- `wave`: each wave gets its own edges and always five groups `q1`–`q5`; duplicate edges leave a group empty in that wave (its bounds are `null`).
- Values are the cohort's observed values (evidence, not deceased, not missing), unweighted. A household concept counts once per person, read for their household, as charts do (`chart_unit`).
- Labels use `distributions.bucket_label` (`R2,000–<5,000`, `65+`). Wave-mode labels are `Quintile 1 (lowest)` … `Quintile 5 (highest)`; their bounds go in the payload per wave.

`distributions` adds `percentile` and `bucket_label` to its root exports; nothing else changes there.

### 2.3 States and aggregates (`domain/states.py`, `domain/trajectory.py`)

```python
class StateKind(StrEnum):
    VALUE = 'value'; OTHER = 'other'; MISSING = 'missing'; DECEASED = 'deceased'; NO_EVIDENCE = 'no_evidence'

@dataclass(frozen=True)
class TrajectoryState:
    key: str
    label: str | None                                   # None for MISSING/DECEASED/NO_EVIDENCE (labels in the catalogue)
    kind: StateKind
    members: tuple[str, ...] = ()                        # OTHER: folded state keys, concept order
    bounds: tuple[tuple[float | None, float | None] | None, ...] = ()   # binned VALUE: per wave; () otherwise

@dataclass(frozen=True)
class StateSpace:
    states: tuple[TrajectoryState, ...]   # value states (concept or ascending bin order), *other, *missing, *deceased, *no_evidence
    def index(self, observation: Observation) -> int   # classify
    def condition(self, wave: int, key: str) -> WaveCondition   # raises InvalidTrajectory for an unknown key

def state_space(concept, edges_by_wave, binning, paths: Mapping[tuple[Observation, ...], int]) -> StateSpace

@dataclass(frozen=True)
class WaveCounts:
    wave: int
    counts: tuple[int, ...]                      # per state index; sums to the cohort size
    missing: Mapping[MissingReason, int]         # the *missing state broken down, reasons that occur only

@dataclass(frozen=True)
class Trajectory:
    concept: str
    binning: Binning | None
    baseline_wave: int
    size: int
    space: StateSpace
    waves: tuple[WaveCounts, ...]                # WAVES order
    paths: Mapping[tuple[int, ...], int]         # state index per wave → people

@dataclass(frozen=True)
class TransitionMatrix:
    from_wave: int; to_wave: int
    counts: tuple[tuple[int, ...], ...]          # [from state][to state]
    row_percent: tuple[tuple[float | None, ...], ...]   # of the row total; None for an empty row

@dataclass(frozen=True)
class Flow:
    from_wave: int; source: int; target: int; count: int   # to_wave = from_wave + 1; zero flows omitted

def trajectory(concept, binning, cohort, space, paths) -> Trajectory   # folds raw paths into state paths
def matrix(trajectory, from_wave, to_wave) -> TransitionMatrix          # any from_wave < to_wave
def flows(trajectory) -> tuple[Flow, ...]                               # adjacent wave pairs
```

### 2.4 Timeline (`domain/timeline.py`)

```python
TIMELINE_HEADER = ('interview_outcome', 'age')

@dataclass(frozen=True)
class WaveStatus:
    wave: int
    status: Literal['observed', 'deceased', 'no_evidence']
    hhid: int | None                 # the person's person_wave household in the wave

@dataclass(frozen=True)
class TimelineRow:
    concept: str
    cells: tuple[Observation | None, ...] | None   # per wave; None where the wave status is not 'observed'; row None when the concept no longer exists

@dataclass(frozen=True)
class PersonTimeline:
    pid: int
    waves: tuple[WaveStatus, ...]
    rows: tuple[TimelineRow, ...]

def timeline_keys(domain_keys: Sequence[str]) -> tuple[str, ...]   # TIMELINE_HEADER + domain keys, first occurrence kept
def person_timeline(pid, keys, marks: PersonMarks) -> PersonTimeline
```

Numbers in the timeline are unbinned (`edges=None`), so cells hold raw values for sparklines.

### 2.5 Ports and DTOs (`application/ports.py`, `application/dtos.py`)

```python
class ConceptPlans(Protocol):  # satisfied by ConceptsFacade, as in distributions
    def get_concept(self, key: str) -> Concept: ...
    def plan(self, key: str, wave: int) -> ValuePlan: ...


@dataclass(frozen=True)
class MemberPage:
    total: int
    members: tuple[tuple[int, tuple[Observation, ...]], ...]  # (pid, one observation per wave), ascending pid


@dataclass(frozen=True)
class PersonMarks:
    evidence: tuple[bool, ...]  # per wave
    households: tuple[int | None, ...]  # per wave, person_wave.hhid
    observations: tuple[tuple[Observation, ...], ...]  # per plan, per wave


class TrajectoryReader(Protocol):
    def values(self, plan: TrajectoryPlan, cohort: Cohort, waves: tuple[int, ...]) -> Mapping[int, Mapping[float, int]]:
        """Per requested wave, how many cohort members hold each observed value of the concept: those with evidence,
        not deceased, value not missing. Edges in the plan are ignored."""

    def paths(self, plan: TrajectoryPlan, cohort: Cohort) -> Mapping[tuple[Observation, ...], int]:
        """How many cohort members share each four-wave tuple of observations. A number's plan must have edges in
        every wave (raise ValueError otherwise)."""

    def members(
        self, plan: TrajectoryPlan, cohort: Cohort, selection: Selection, limit: int | None, offset: int
    ) -> MemberPage:
        """Cohort members matching every condition (and `selection.pid` if set), ascending pid; `limit` None is all."""

    def person(self, plans: tuple[TrajectoryPlan, ...], pid: int) -> PersonMarks:
        """One person's evidence, household and observations in every wave, for each plan."""
```

The adapter's SQL contract (`explorer/persistence/duckdb/trajectories/reader.py`):

- Cohort: `SELECT pid FROM person_wave WHERE wave = $baseline` intersected with `unnest($persons)`; or `unnest($persons)` alone.
- Per wave *w*: `evidence` = a `person_wave` row for `(pid, w)`. `deceased` = the death plan's relation (`concepts.values.relation`) reads a state in `death_states`. The concept reading comes from `relation(plan.value)` joined on `pid`, or for a household plan on the person's `person_wave.hhid` in *w*. No row → `missing='no_record'`; no sources → `missing='not_collected'`.
- Bins: `bin` = the number of edges `<=` value (`list_count(list_filter($edges, e -> e <= value))` or an equivalent `CASE`). No other arithmetic.
- `paths` groups by the four observations (`GROUP BY ALL`); `members` compiles each `WaveCondition` field to a `WHERE` term mechanically.
- The adapter decides nothing: no precedence, no folding, no edges.

### 2.6 Use cases and facade

```python
class TrajectoriesFacade:
    @classmethod
    def from_ports(cls, *, reader: TrajectoryReader, concepts: ConceptPlans) -> TrajectoriesFacade

    def trajectory(self, key: str, cohort: Cohort, binning: Binning | None) -> Trajectory:
        """`binning` None picks the default. Raises ConceptNotFound, InvalidTrajectory (binning on a category,
        fixed without buckets, too many bins)."""
    def matrix(self, trajectory: Trajectory, from_wave: int, to_wave: int) -> TransitionMatrix
    def flows(self, trajectory: Trajectory) -> tuple[Flow, ...]
    def members(self, trajectory: Trajectory, cohort: Cohort, at: Mapping[int, str], pid: int | None,
                limit: int | None, offset: int) -> MemberPage:
        """`at` maps waves to state keys of `trajectory`; InvalidTrajectory for an unknown wave or key."""
    def state_paths(self, trajectory: Trajectory, page: MemberPage) -> tuple[tuple[int, tuple[int, ...]], ...]:
        """Each member's state index per wave."""
    def timeline(self, pid: int, domain_keys: Sequence[str]) -> PersonTimeline:
        """Raises PersonNotFound when the person has no person_wave row in any wave."""
```

`build_trajectory` makes up to three calls: `values` (quantile binning only: the baseline wave, or all four), then `paths`. `members` rebuilds nothing: it takes the `Trajectory` the route already built, so its state space is the one the client saw.

Composition: `build_trajectories(connection, concepts) -> TrajectoriesFacade` in `composition.py`. Import-linter: add `explorer.modules.trajectories` to the "no adapters" source list and a "trajectories internals only through the module root" contract.

## 3. Backend: `households` module and card additions

```text
explorer/modules/households/
  __init__.py, facade.py
  domain/continuity.py        Link, Frame, main_line
  application/ports.py        HouseholdLinks
  application/use_cases.py    filmstrip
explorer/persistence/duckdb/households/links.py   DuckDbHouseholdLinks
```

```python
@dataclass(frozen=True)
class Link:
    from_wave: int; from_hhid: int; to_wave: int; to_hhid: int; shared: int   # resident overlap, household_transitions

@dataclass(frozen=True)
class Frame:
    wave: int
    hhid: int | None      # None: the main line does not reach this wave
    shared: int | None    # residents shared with the previous frame towards the anchor; None for the anchor

def main_line(anchor_wave: int, anchor_hhid: int, links: Callable[[int, int], tuple[Link, ...]]) -> tuple[Frame, ...]:
    """Four frames, WAVES order. From the anchor, step forward and backward one wave at a time to the linked
    household sharing the most residents (ties: lower hhid); stop when there is none."""

class HouseholdLinks(Protocol):
    def links(self, wave: int, hhid: int) -> tuple[Link, ...]:
        """household_transitions rows touching (wave, hhid), in either direction."""

class HouseholdsFacade:
    def filmstrip(self, wave: int, hhid: int) -> tuple[Frame, ...]
```

`DomainsFacade` gains two methods, both thin wrappers over the existing `domain_cards` logic:

```python
def card(self, key: str, wave: int, *, pid: int, hhid: int | None,
         persons: frozenset[int] | None, cohort_name: str | None) -> ConceptCard
def household_cards(self, identifier: str, wave: int, *, hhid: int,
                    persons: frozenset[int] | None, cohort_name: str | None) -> tuple[ConceptCard, ...]
    """Cards for the domain's household concepts only, compared with the households of `persons` (or all)."""
```

## 4. API

All trajectory endpoints read the cohort the way `/cohort` does today: the active saved cohort (cookie or `cohort_id`) if any, else `wave` (the baseline wave) and the `f=` filters plus translated legacy parameters. `app.py` passes a `resolve_cohort() -> tuple[Cohort, PredicateData]` callable into the blueprint. Errors use the existing `{"error": {"status", "message"}}` shape; `InvalidTrajectory` → 400, `ConceptNotFound` and `PersonNotFound` → 404.

### 4.1 URL state (frontend and API share it)

| Parameter | Meaning | Default |
|---|---|---|
| `wave`, `f=` … | Baseline wave and filters (existing codecs) | existing |
| `t` | `<concept>[:bins=fixed\|baseline\|wave]` | `employment_status`, not written until changed |
| `view` | `sankey` (labelled "Flows") \| `matrix` \| `dots` (labelled "Individuals") | `sankey`, not written (D11) |
| `from`, `to` | Matrix wave pair, `from < to` | baseline and the next wave (3 and 4 when the baseline is 4) |
| `pct` | Matrix percentage basis: `row` \| `col` \| `total` (the `Heatmap` toggle) | `row`, not written |
| `at` | Repeatable `<wave>:<state key>`, ANDed; selects the people list | none (no list shown) |
| `page` | People list page (40 per page) | 1 |
| `domain` | Person and household pages: the domain shown | `finances` (person); first domain with a household concept (household) |
| `cell` | Person page: the concept whose detail card is shown, at `wave` | none |

The frontend owns `features/trajectories/params.ts` (`t`, `view`, `from`, `to`, `at`, `page`) with a parse/format round-trip test, in the style of `features/charts/params.ts`.

### 4.2 `GET /trajectories`

Query: cohort parameters, `t`, `view`, and for the matrix `from`, `to`. One `view` per request; only that view's block is sent. The example is abridged (two of six bins, two waves); the PR 0 fixtures are complete and internally consistent.

```json
{
  "concept": "household_income",
  "binning": "fixed",
  "baseline_wave": 1,
  "size": 17205,
  "filters": ["age:15..64"],
  "warnings": [],
  "states": [
    {"key": "0..<2000", "label": "R0–<2,000", "kind": "value", "bounds": [[0, 2000], [0, 2000], [0, 2000], [0, 2000]]},
    {"key": "2000..<5000", "label": "R2,000–<5,000", "kind": "value", "bounds": [[2000, 5000], [2000, 5000], [2000, 5000], [2000, 5000]]},
    {"key": "*missing", "kind": "missing"},
    {"key": "*deceased", "kind": "deceased"},
    {"key": "*no_evidence", "kind": "no_evidence"}
  ],
  "waves": [
    {"wave": 1, "counts": [9120, 8034, 51, 0, 0], "missing": {"no_record": 51}},
    {"wave": 2, "counts": [6310, 6725, 840, 410, 2920], "missing": {"no_record": 800, "missing_code": 40}}
  ],
  "dots": {"paths": [[0, 0, 0, 0, 3011], [1, 1, 0, 4, 214]]}
}
```

- `states[].bounds` only for binned value states (`[low, high]`, `null` for an open side, `null` for a wave-mode group empty in that wave); `members` (folded state keys) only for `*other`; `label` absent for the three special states, whose labels come from the catalogue (§4.7). Category value states carry `label` because automatic concepts are not in the catalogue.
- `waves[].counts` is per state index and sums to `size`.
- `dots.paths`: state index per wave 1–4, then the count; largest first.
- `view=matrix` replaces `dots` with `"matrix": {"from": 1, "to": 2, "counts": [[...]], "row_percent": [[...]]}`. Row and column totals are `waves[from].counts` and `waves[to].counts`, not repeated.
- `view=sankey` replaces it with `"flows": [[1, 0, 0, 7310], [1, 0, 3, 640]]` (`from_wave, source, target, count`; adjacent pairs; zeros omitted). Node sizes are `waves[].counts`.

### 4.3 `GET /trajectories/people`

Query: cohort parameters, `t`, `at` (repeatable) or `pid`, `page`.

```json
{"total": 412, "page": 2, "pages": 11, "people": [[100234, [0, 1, 1, 3]], [100871, [0, 1, 1, 0]]]}
```

State indexes refer to `/trajectories`' `states` for the same `t` and cohort. With `pid`, `total` is 1 or 0 (not in the cohort).

### 4.4 `GET /trajectories.csv`

Replaces `/cohort.csv`. Same query as `/trajectories`; streams `baseline_wave,pid,wave,state,state_label` for every cohort member and wave, ascending pid.

### 4.5 `GET /people/<pid>/timeline` (in `app.py`)

Query: `domain`, `wave`, `cell`.

```json
{
  "pid": 301234,
  "domain": "finances",
  "waves": [
    {"wave": 1, "status": "observed", "hhid": 101011},
    {"wave": 2, "status": "observed", "hhid": 201455},
    {"wave": 3, "status": "deceased", "hhid": null},
    {"wave": 4, "status": "no_evidence", "hhid": null}
  ],
  "rows": [
    {"concept": "interview_outcome", "cells": ["interviewed", "interviewed", null, null]},
    {"concept": "age", "cells": [41, 43, null, null]},
    {"concept": "household_income", "cells": [3500, {"missing": "missing_code"}, null, null]},
    {"concept": "adult.a_xyz", "cells": ["2", "1", null, null]},
    {"concept": "old_removed_key", "removed": true}
  ],
  "concepts": {"adult.a_xyz": {"title": "…", "kind": "category", "unit": "", "states": [{"key": "1", "label": "Yes"}, {"key": "2", "label": "No"}]}},
  "detail": null
}
```

- A cell is a number (value), a string (state key), `{"missing": reason}`, or `null` where the column's status is not `observed`.
- `concepts` describes only automatic concepts in `rows`; curated ones are in the catalogue.
- `detail`, when `cell` names a row concept: `{"card": WireIndicatorCard, "indicator": IndicatorMetadata}` (the existing serializers) for that concept at `wave`, reading household concepts for `waves[wave-1].hhid`.

### 4.6 Household endpoints (in `app.py`)

`GET /households/<wave>/<hhid>/cards?domain=` → `{"domain": "finances", "cards": [WireIndicatorCard…], "indicators": {key: IndicatorMetadata}}` (`indicators` for automatic concepts only). A domain with no household concepts gives `"cards": []`.

`GET /households/<wave>/<hhid>/filmstrip?residents=0|1` →

```json
{
  "frames": [
    {"wave": 1, "hhid": 101011, "shared": 3, "family": {"nodes": [0, 1], "links": [0], "readings": [], "notes": []}, "layout": 0},
    {"wave": 2, "hhid": 201455, "shared": null, "family": {…}, "layout": 1},
    {"wave": 3, "hhid": null},
    {"wave": 4, "hhid": null}
  ],
  "family_tables": {"nodes": [], "readings": [], "links": []},
  "layouts": []
}
```

Family references, tables and layouts reuse `story_snapshots`' deduplicated shapes, so the existing diagram component renders each frame.

### 4.7 Catalogue

`/metadata` replaces `state_labels` and `states` (the employment states) with `trajectory_states: {"*missing": "Not recorded", "*deceased": "Recorded deceased", "*no_evidence": "No wave evidence"}`.

### 4.8 Payload examples

PR 0 commits the examples above as complete files under `tests/fixtures/trajectories/` (`dots.json`, `matrix.json`, `sankey.json`, `people.json`, `timeline.json`, `household_cards.json`, `filmstrip.json`). Frontend PRs build and test against them; API tests assert that real responses validate against the same Zod schemas through the contract check (`scripts/verify_protocol_cache.js`).

## 5. Frontend

```text
app/cohort/page.tsx                    Server Component (removed from legacyClientRoutes)
app/people/[pid]/page.tsx              Server Component; passes the timeline into the legacy PersonView slot
app/households/[wave]/[hhid]/page.tsx  Server Component (removed from legacyClientRoutes); slots into HouseholdView
features/trajectories/
  api.ts            Zod schemas and server fetchers for §4.2–4.4; client fetch for person tracing (/api rewrite)
  params.ts         codec for t, view, from, to, at, page (+ params.test.ts)
  sankey.ts         pure Sankey layout (+ sankey.test.ts); no new dependency
  components/
    TrajectoryControls.tsx   client leaf: concept picker (features/filters ConceptPicker), binning select, view links
    WaveSummary.tsx          per-wave counts with links to at=<wave>:<state>
    DotDiagram.tsx           client leaf (canvas)
    TransitionMatrix.tsx     server; each cell links to at=<from>:<s>&at=<to>:<t>
    SankeyDiagram.tsx        server SVG; each flow links to its people list
    TrajectoryPeople.tsx     server paged list for at=, each row's path and a person link
  index.ts
features/cohorts/components/
  CohortBaseline.tsx         baseline size and wave (moved from components/cohort.tsx)
  SaveCohort.tsx             client leaf, moved unchanged
features/people/
  api.ts, params.ts (domain, cell), index.ts
  components/PersonTimeline.tsx, Sparkline.tsx, DomainPicker.tsx, CellDetail.tsx
features/households/
  api.ts, index.ts
  components/FamilyDiagram.tsx, FamilyLegend.tsx, FamilyEvidence.tsx   moved from components/family.tsx
  components/Filmstrip.tsx, HouseholdCards.tsx
features/domains/components/ConceptCard.tsx   the percentile card, moved from components/person.tsx
```

- **Cohort page:** `CohortBaseline`, `TrajectoryControls`, `WaveSummary`, the chosen view, and `TrajectoryPeople` when `at` or a traced `pid` is set. Filter conditions are the shell's chips; `baseline_description` goes.
- **Dot diagram:** one dot per person per wave, drawn from `dots.paths`. Within a state row, dots are ordered by path, so each path group is contiguous in every column. Colour by a reference wave and transition highlighting work on path groups, as today. Hover shows the path group ("412 people: A → B → C → D"); click opens its people list (`at` for all four waves). Tracing a person ID fetches `/trajectories/people?pid=` and highlights that person's path group, with its size.
- **Matrix and Sankey:** server-rendered, no client JS; every cell or flow is a link to its people list.
- **Person timeline grid:** rows are `TIMELINE_HEADER` then the domain's concepts; columns are waves. Column headers carry the status and link household (to the household page) and set `wave`. Columns that are `deceased` or `no_evidence` render as one merged cell. Number rows show a four-point sparkline and the values; category rows show state labels; missing cells show the reason. Clicking a row sets `cell`, and `CellDetail` renders the `ConceptCard` for that concept at `wave`. `DomainPicker` lists built-in and user domains (`domain=`) with a link to the domain editor. The timeline replaces the wave cards and the indicator card grid in `components/person.tsx`, which keeps the context, fields, family strip and memberships.
- **Household page:** `HouseholdCards` (domain picker plus `ConceptCard`s for the household concepts) and `Filmstrip` (four frames, `FamilyDiagram` per frame, the shared-resident count between frames, an empty frame where the main line stops), slotted into a new `HouseholdView` client wrapper around the legacy `Household` component.
- Visual detail (colours, spacing, typography) is left to the design audit; components use CSS Modules and tokens, with no new global selectors.

## 6. Legacy code deleted

Completed on 2026-11-14.

| Deleted | Where |
|---|---|
| `explorer/cohorts.py` (`EmploymentState`, `STATE_LABELS`, `CohortObservation`, `WaveSnapshot`, `CohortHistory`, `trajectories`, `employment_state`, `cohort_history`, `baseline_description`) | PR E |
| `explorer/api.py` (`CohortSummary`; `FamilySnapshot`, `ResidencyView`, `RESIDENCY_VIEWS` move to `protocol.py`) | PR C |
| `protocol.py`: `CohortData`, `TrajectoryValues`, `state_labels`/`states` in `Metadata`; `PersonData.indicator_cards`, `domain_indicators`, `domain_tabs`, `selected_domain` | PR E |
| `app.py`: `GET /cohort` page payload and `/cohort.csv`, `saved_history`, `follow_state`, the `cohort_wave`/`cohort_follow`/`cohort_state` navigation context, the person route's card building | PR E |
| `tests/test_cohorts.py`, `tests/test_saved_trajectories.py`, the trajectory part of `tests/test_protocol.py` | PR E (after the parity test in PR B has passed) |
| `frontend/components/cohort.tsx`, `components/trajectories.tsx`, `components/family.tsx` (moved); cohort and trajectory types in `lib/api.ts`/`lib/protocol.ts` | PRs F, H, E |

Lint exemptions removed with them:

- `pyproject.toml` ruff format exclude and per-file-ignores (all three lists): `cohorts` and `api` from the `explorer/{…}.py` glob; `cohorts` and `saved_trajectories` from the `tests/test_{…}.py` glob.
- `frontend/eslint.config.mjs`: `@/components/cohort` from `legacyComponents`; `app/cohort/page.tsx` and `app/households/\[wave\]/\[hhid\]/page.tsx` from `legacyClientRoutes`.
- import-linter "modules do not import legacy code": remove `explorer.cohorts` (PR E) and `explorer.api` (PR C). The new `explorer.api` package is already forbidden to modules by the "no adapters, delivery, composition or infrastructure" contract.

## 7. PR split

Every PR is at most 20 production files. Tests and fixtures do not count.

| PR | Content | Depends on | Parallel |
|---|---|---|---|
| **0 Contracts** | `trajectories/domain/observations.py` and `application/ports.py`, `dtos.py` as specified in §2 (types only, no logic); `households/domain/continuity.py` types and `application/ports.py`; the seven payload fixtures (§4.8); move the percentile card into `features/domains/components/ConceptCard.tsx` with no behaviour change | — | first, alone |
| **A Trajectories module** | rest of `explorer/modules/trajectories` (binning, states, trajectory, timeline, use cases, facade, errors, root exports); `distributions` root exports; import-linter contracts | 0 | with B, D, F1, F2, G, H |
| **B DuckDB reader** | `persistence/duckdb/trajectories/{__init__,reader}.py`; `build_trajectories` in `composition.py`; a legacy parity test | 0 | with A, D, F1, F2, G, H |
| **C API** | `explorer/api/{__init__,trajectories}.py` blueprint (§4.2–4.4); timeline route (§4.5); catalogue `trajectory_states`; delete `explorer/api.py`; `app.py` wiring | 0; merges after A and B | built in parallel against the facade signature (§2.6) |
| **D Households and cards** | `explorer/modules/households`; `persistence/duckdb/households/links.py`; `DomainsFacade.card` and `household_cards`; household cards and filmstrip routes (§4.6); composition | 0 | with A, B, F1, F2, G, H |
| **F1 Cohort page** | `features/trajectories` except `DotDiagram`; `features/cohorts` moves; `app/cohort/page.tsx` server page | 0 (fixtures) | with A, B, D, F2, G, H; near the 20-file limit, so if it goes over, the `features/cohorts` move goes to F2 |
| **F2 Dot diagram** | `features/trajectories/components/DotDiagram.tsx` and its CSS; props `{states, waves, paths, labels, query}` fixed in PR 0's fixture | 0 | with F1 (disjoint files; F1 renders a placeholder until F2 lands) |
| **G Person timeline** | `features/people`; person page server composition; `components/person.tsx` slot | 0 (fixtures, ConceptCard) | with all above |
| **H Household page** | `features/households` (family moves, filmstrip, cards); household server page and `HouseholdView` | 0 (fixtures, ConceptCard) | with all above |
| **E Legacy removal** | everything in §6 not already removed; lint exemptions | C, D, F1, F2, G, H merged | last |

Integration after C, F1, F2, G and H: run the contract check against the live API, then E. Each parallel PR uses its own worktree; backend PRs touch disjoint files except `composition.py` and `pyproject.toml` (B and D each add one function or contract; merge conflicts are trivial).

## 8. Tests per layer

| Layer | Tests |
|---|---|
| Domain (pure) | `classify` precedence for every evidence/deceased/reading combination; `quantile_edges` on ties, a single value, empty input; `bin_edges` for each binning mode, including values below the baseline minimum and wave-mode empty groups; `state_space` folding (9 and 25 categories, frequency ties in concept order), empty-state dropping, `*other` membership; `fixed` with more than 7 edges and without buckets raise; `matrix` and `flows` sums against `waves[].counts`; `condition` round trip (state → condition → classify selects exactly that state); `main_line` with ties, gaps and an anchor in each wave; `timeline_keys` deduplication |
| Application (fake ports) | `build_trajectory` calls `values` only for quantile binning, with the right waves; `members` passes the conditions for `*other`, `*missing` and bins; unknown `at` key and wave raise; `timeline` raises `PersonNotFound`; `filmstrip` walks both directions |
| Adapter (real `nids.duckdb`) | **Parity:** for wave-1 and wave-2 baselines, `employment_status` with `unemployed_strict`+`unemployed_discouraged` summed and `*missing` as `not_recorded` matches legacy `cohort_history` per-wave counts and transitions exactly (deceased parity was checked on 2026-11-13: identical in every wave); household concept read through `person_wave.hhid`; bins at edges (value equal to an edge goes up); `members` totals equal the matching `paths` counts; `person` for a known deceased person; `HouseholdLinks` against a known `household_transitions` pair |
| API | Response shape for each view, people (including `pid`), CSV header and row count, timeline (including a removed concept and an automatic one), household cards and filmstrip; 400 for a bad `t`, `bins`, `view`, `from`/`to`, `at`; 404 for an unknown concept or person |
| Frontend (vitest) | `params.ts` round trips and defaults; Zod schemas parse every fixture; `sankey.ts` layout (node heights proportional, flows conserve counts); dot-diagram layout function (pure helper exported from `DotDiagram.tsx`'s module) places each path group contiguously |

Run only the focused tests for the files a PR touches.

## 9. Room for phases 4–6

- **Phase 4 compare:** a `Cohort` is a value; comparing cohorts A and B means building two trajectories. Household cohorts add a household `Cohort` and unit, and the reader joins household plans directly.
- **Phase 5 temporal rules:** `Observation` and the precedence rule are what "a gap must never count as a state change" needs. The rules compiler can reuse the per-wave observation SQL.
- **Phase 6:** life events become another timeline row source. The household continuity network extends `households` (`main_line` becomes one view of the full link graph), and family graphs move into `households` (or `kinship`) then.

## 10. Risks

- **Path count growth.** High-cardinality category concepts (education has 25 states) give thousands of raw observation paths before folding. They are folded server-side; measure `paths` time on `highest_education` with a wave-1 baseline in PR B and report it to the performance audit.
- **Per-request recomputation.** `/trajectories/people` rebuilds the trajectory (one or two grouped queries) to share its state space. Survey data is immutable while the app runs, so a facade-level cache is safe if the performance audit wants one.
- **Large `persons` lists.** Saved cohorts and filters pass up to ~50k IDs as a list parameter, as distributions already do. The performance audit owns any change.
- **Behaviour changes users will notice:** employment shows four states instead of three (strict and discouraged are separate concept states); tracing a person highlights their path group, not a single dot; the person page loses the four wave cards; the cohort page loses the per-person employment-label table in favour of the path list.
