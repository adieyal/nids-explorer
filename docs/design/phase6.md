---
last_updated: 2026-11-13
status: agreed 2026-11-13 (design agent, autonomous delivery)
---

# Phase 6 design: relational rules, life events, household graph

This is the build contract for phase 6 of `docs/EXPLORER_PLAN.md`. Implementation PRs build in parallel from the contracts here: node types, grammar additions, JSON documents, concept definitions, ports, payloads and fixture rows. If a contract has to change, change it in this file first; don't patch it in a running PR.

Read alongside: `docs/ARCHITECTURE.md`, `docs/design/phase5.md` (the rule language this extends), ADRs 0004, 0007, 0008, 0012–0015, and the new ADRs 0016–0019.

**Phase 5 is designed but not built.** Everything in §2–§5 extends phase 5's contracts (the `language` module, grounding, the compiler, derived concepts) and starts only after phase 5's API PR (P5-6) merges. The kinship module and the household network (§6, §7) don't depend on phase 5 and start at once (§13).

## 0. Decisions at a glance

| # | Question | Decision | Record |
|---|---|---|---|
| 1 | Relational functions | Three additions to the grammar: **relative-qualified readings** (`mother.age@2`, `partner.employment_status = employed`), **`moved(a, b)`** (a predicate) and **`resident_overlap(household@a, household@b)`** (a value). `household@w` exists only as an argument of `resident_overlap`. All are additive nodes and document kinds on phase 5's tree | ADR 0016, §2 |
| 2 | `lives_with(relation)` | **Not a function.** Co-residence becomes three curated *relation concepts*, `mother_coresidence`, `father_coresidence` and `partner_coresidence`, with states such as `co_resident` and `in_other_household`. As concepts they work in charts, trajectories, the timeline, chips and cohorts, which a predicate would not | ADR 0018, §4 |
| 3 | `mother`, `father`, `partner` | Mother and father are `best_mthpid`/`best_fthpid` (a superset of the roster's IDs, never conflicting, constant per person). Partner is the roster's `r_parhpid` on the person's resident row. Roster codes say when a relative is absent (77, partner 66) or deceased (44) | §1.3, §2.3 |
| 4 | Absent person or household | Kleene, as ADR 0004: a reading of a relative who isn't linked is missing with a new reason, **`no_relative`**; `moved` and `resident_overlap` are UNKNOWN when either wave has no resident household | §2.3 |
| 5 | `define` | **Not shipped.** Named rules stay flag concepts (phase 5). A new wave reference **`@previous`**, allowed only in concept definitions, lets a flag concept describe a change since the previous wave, which is what life events need. `define` stays reserved; if it ships later its document kind is `apply`, not phase 5's proposed `call`, which is already a value kind | ADR 0016, §2.6 |
| 6 | "Moved" | The person's household at *b* is **not the continuation** of their household at *a*: continuation is a mutual best match by shared residents (ties: lower hhid), computed on the direct pair of waves. No threshold; head changes and non-resident roster rows don't count. 8,605 moves between adjacent waves | ADR 0017, §3 |
| 7 | Several households in one wave | A person is resident in **at most one** household per wave (measured: no exceptions), so `household@w` is the resident household. Non-resident roster listings (2,427 people in wave 4 have more than one roster row) are shown in panels, never used by rules | §1.2 |
| 8 | Life events | **Nine curated flag concepts** (`event_birth`, `event_death`, `event_marriage`, `event_separation`, `event_moved_household`, `event_job_gained`, `event_job_lost`, `event_school_entry`, `event_school_exit`) in `concepts.toml` and a built-in **`life_events` domain**. Read-only; "Copy to my concepts" makes an editable `my.` concept. No `events` module | ADR 0018, §5 |
| 9 | Event surfaces | Person page: an event strip above the timeline (the `life_events` domain's yes cells). Cohort page: an events table (count and share of observed, waves 2–4) from a new `GET /distribution/states`. Filters: the concepts are chips (`event_marriage:yes@3`) | §5.4, §11, §12 |
| 10 | Household continuity network | The connected component of a household over adjacent-wave resident links, all four waves, with splits, merges and continuation links marked. Components are small (largest 21 households, median 4), so the view shows the whole component. Served by `households` | ADR 0019, §6 |
| 11 | Cross-household kinship | A new **`kinship`** module: relatives per person and wave with co-residence status (the "Family elsewhere" panel), and the household family graph moved out of legacy `family.py` and `layout.py` | ADR 0019, §7 |
| 12 | Household cohorts | **Deferred again.** A household-wave has no identity across waves (each wave's hhids are disjoint, and 4,752 households split), so the cohort consumers that matter (trajectories, compare) have no defined meaning for them. The person side covers household questions through relation concepts, events and `moved` | ADR 0019, §8 |
| 13 | Query cost and materialisation | Measured on the full file: continuation links for all six wave pairs 41 ms; `exists waves a -> b: moved(a, b)` 57–59 ms on the fly (25–28 ms from a TEMP table); a relative's reading 7 ms; co-residence in every wave 28 ms. **No materialised table and no database rebuild.** One SQL fragment module (`persistence/duckdb/households/graph.py`) is the single place to swap in a table later | ADR 0016, §9 |
| 14 | Enrolment for school events | New curated concept `currently_enrolled`. Wave 4 splits the question by interview year (`a_ed14cur`, `a_ed15cur`), so a concept source gains **`skip_null`**: a NULL counts as no record and the next source in the *same module* is tried | §4.3 |
| 15 | Modules | `language` (new nodes), `concepts` (relation concepts, `skip_null`, seeds), `domains` (`life_events`, family domain rows), `distributions` (state counts), `households` (network), new `kinship`. `family.py` and `layout.py` are deleted | ADR 0019, §10 |

---

## 1. What the data holds

Checked read-only on `data/derived/nids.duckdb` (DuckDB 2.0.0) on 2026-11-13. Scripts lived under `/tmp` and are not committed.

### 1.1 Tables

- `household_membership(wave, hhid, pid, r_pres, r_relhead, r_mthpid, r_fthpid, r_parhpid, …)`: the roster. `r_pres` 1 resident, 2 non-resident, 3 deceased (waves 2–4). Rows: 31,144 / 36,156 / 42,150 / 49,540; households 7,296 / 9,127 / 10,219 / 11,895.
- `person_wave(wave, pid, hhid, is_resident, best_mthpid, best_fthpid, …)`: one row per person and wave (31,141 / 35,216 / 42,736 / 52,764). For residents `hhid` always equals the roster's resident household (checked: 0 disagreements). Some non-residents carry an `hhid` too (876, 708, 883 in waves 2–4).
- `household_transitions(from_wave, from_hhid, to_wave, to_hhid, shared_residents, from_residents, to_residents, share_of_origin, share_of_destination)`: adjacent waves only, built from residents (`r_pres = 1`) by `scripts/build_dataset.py`. 32,100 links.
- `link_person_wave(pid, wave, ind_outcome, …)`: outcome 8 is "deceased this wave" (876 / 708 / 883 in waves 2–4).
- Household IDs are disjoint per wave, so a household never keeps its hhid across waves.

### 1.2 Several household associations in one wave

| wave | people with >1 roster row | of whom resident in 2 households |
|---|---|---|
| 1 | 3 | 0 |
| 2 | 928 | 0 |
| 3 | 1,491 | 0 |
| 4 | 2,427 | 0 |

Nobody is resident in two households in the same wave. **Decision:** `household@w` is the person's resident household (`person_wave.hhid` where `is_resident`); a person with no resident household in `w` has no household there. Non-resident roster rows appear in the household page's roster and in the kinship panel's evidence, but no rule reads them.

### 1.3 Relatives

| relative | source | recorded (waves 1–4) | notes |
|---|---|---|---|
| mother | `person_wave.best_mthpid` | 14,181 / 17,891 / 20,163 / 23,190 | Superset of the roster's `r_mthpid` for residents (roster-only IDs: 0); conflicts with the roster: 30–96 per wave; never more than one distinct mother per person across waves |
| father | `person_wave.best_fthpid` | 6,998 / 8,580 / 9,399 / 10,422 | Same properties |
| partner | `household_membership.r_parhpid` > 100 | 7,059 / 5,727 / 6,453 / 7,552 | 385 people have different partners across waves; 24 person-waves have two partner IDs on two roster rows |

`best_*pid` holds only IDs or NULL. The roster adds what the IDs can't: `r_mthpid`/`r_fthpid` 77 "absent" and 44 "deceased"; `r_parhpid` 0 "no spouse", 44 "deceased", 66 and 77 "partner/spouse not part of this household". In wave 4 the roster says 9,817 residents' mothers are absent and 10,791 deceased.

Relatives' residency, both resident, by wave (mother): same household 12,261 / 15,052 / 16,109 / 17,537; different household 9 / 1,116 / 2,044 / 3,271. Phase 7 quoted "4,922 in a different household" for wave 4; that figure compared `person_wave.hhid` including non-residents. This design uses residency, so the comparable figure is 3,271.

---

## 2. Relational rules (level 3)

### 2.1 Nodes (`explorer/modules/language/domain/tree.py`, additive)

```python
class Relative(StrEnum):
    MOTHER = 'mother'
    FATHER = 'father'
    PARTNER = 'partner'


@dataclass(frozen=True)
class PreviousWave:
    """The survey wave before the wave being read. Concept definitions only (§2.6)."""


type HouseholdWave = ViewWave | FixedWave | WaveVar | PreviousWave  # where a household is taken
type WaveRef = WaveTerm | ObservedWave | PreviousWave  # phase 5's WaveRef plus PreviousWave


# InStates, InRange, IsMissing and Reading gain one keyword-only field, last, default None:
#     of: Relative | None = None
# None reads the person; a Relative reads that relative's value of the concept at the same wave.


@dataclass(frozen=True)
class Moved:
    """The person's resident household at `second` is not the continuation of the one at `first` (§3)."""

    first: HouseholdWave
    second: HouseholdWave


@dataclass(frozen=True)
class HouseholdAt:
    at: HouseholdWave


@dataclass(frozen=True)
class Overlap:
    """Share of `first`'s residents who are residents of `second`."""

    first: HouseholdAt
    second: HouseholdAt


type Condition = InStates | InRange | IsMissing | Compare | Moved
type Value = Reading | Number | Arithmetic | Call | Members | Overlap
```

`WaveTerm` (binder terms) is unchanged: `PreviousWave` is never a binder term. Helpers: `conditions()` includes `Moved`; `concepts_read()` includes relative readings; `readings(predicate, view_wave)` returns `frozenset[ReadingKey]` with `type ReadingKey = tuple[str, int] | tuple[str, int, Relative]` (phase 5's two-element keys unchanged for the person's own readings); new `household_waves(predicate, view_wave) -> frozenset[int]` lists the waves at which households are read after grounding.

### 2.2 Grammar (additions to phase 5 §1.3)

```ebnf
primary     = "(" expression ")" | atom | test | moved ;
moved       = "moved" "(" hwave "," hwave ")" ;
hwave       = INT | VAR | "view" | "previous" ;

factor      = NUMBER | reading | call | aggregate | overlap | "(" value ")" ;
overlap     = "resident_overlap" "(" household "," household ")" ;
household   = "household" [ "@" hwave ] ;

reading     = [ RELATIVE "." ] CONCEPT [ "@" waveref ] ;
waveref     = INT | VAR | "first" | "last" | "view" | "previous" ;
atom        = [ RELATIVE "." ] CONCEPT ":" ATOM_REST ;
RELATIVE    = "mother" | "father" | "partner" ;
```

- **Lexing.** An identifier that is a `RELATIVE` word immediately followed by `.` is a relative prefix; the concept key follows (`mother.adult.a_marstt` is mother + `adult.a_marstt`). A relative's relative (`mother.mother.age`) is a syntax error: "a relative's relative can't be read; write mother.age".
- **Reserved words** gain `mother father partner moved resident_overlap household previous`. None collides with a curated key, and automatic keys start with a module name.
- **Compact style.** A relative condition is a compact atom with the prefix: `mother.employment_status:employed@2`. `moved(a,b)`; `resident_overlap(household@a,household@b)<0.5`; `@previous` works in atoms (`marital_status:married@previous`).
- **Readable style.** `mother.employment_status@2 = employed`, `moved(a, b)`, `resident_overlap(household@a, household@b) < 0.5`. `household` alone is `household@view`; the formatter omits `@view`, as for readings.
- **Display.** Chips and readable labels say "Mother's employment status".

### 2.3 Semantics

All extend ADR 0004 and ADR 0013 and are defined by the reference evaluator (§2.5).

**Relative readings.** For a person and wave *w*:

1. The person has no record in *w*: the reading is missing with reason `no_record`.
2. Resolve the relative from the person's record in *w*: mother `best_mthpid`, father `best_fthpid`; partner `r_parhpid` > 100 on the person's resident roster row, else on their roster rows in ascending hhid order (first one holding an ID). None: the reading is missing with the new reason **`no_relative`** ("No linked relative").
3. Otherwise the reading is the relative's value of the concept in *w*, with the relative's missing reason if any. A household concept is read for the relative's household in *w*, as rules read household concepts for the person.

`MissingReason.NO_RELATIVE = 'no_relative'` joins the concepts vocabulary, so `mother.age:missing(no_relative)` works and the UI labels it.

**`moved(x, y)`.** Resolve both waves (variables by grounding, `view`, `previous` in definitions). Let *hx*, *hy* be the person's resident households.

| situation | result |
|---|---|
| `x = y` | FALSE |
| either household doesn't exist (no resident household that wave, or no such wave) | UNKNOWN |
| *hy* continues *hx* (§3.1, on the pair (min wave, max wave)) | FALSE |
| otherwise | TRUE |

`moved` is symmetric: `moved(a, b) = moved(b, a)`.

**`resident_overlap(household@x, household@y)`.** Missing (UNKNOWN in comparisons) when either household doesn't exist; `1` when `x = y`; else the shared residents divided by *hx*'s residents, `0` when they share nobody. It is a number with no unit. Not symmetric: it's the share of the first household that is found in the second, like `household_transitions.share_of_origin`.

**Grounding.** `Moved` and `HouseholdAt` substitute wave variables like readings do. `moved(2, 2)` folds to FALSE. Exactness is unchanged: `evaluate(ground(p, w), w, v, h) == evaluate(p, w, v, h)`.

### 2.4 Validation (additions to phase 5 §2.3)

Errors:

- `@previous` or `previous` in a rule: "previous is for concept definitions; in a rule write the wave (marital_status@1) or use exists waves a -> b".
- A relative reading inside `members(…)`: "a relative can't be read inside members(…)".
- An unbound variable in `moved` or `household@`: phase 5's message.
- The cap of 32 distinct readings counts relative readings as readings and each household wave as one reading.

Warnings:

- `moved(x, x)` with equal constant waves: "moved(2, 2) compares a household with itself and is always false".
- A relative reading of `partner` at wave 2 or 3: "partner is often unrecorded in waves 2 and 3 (about 26,000 people a wave), so most readings there are missing". (§1.3; measured in §4.2.)

### 2.5 Reference evaluator

`evaluate(predicate, view_wave, values, households=None) -> Truth`:

- `values: Mapping[ReadingKey, Observed]` (phase 5's mapping, now also keyed by relative readings).
- `households: HouseholdFacts | None`, required when the predicate contains `Moved` or `Overlap`:

```python
@dataclass(frozen=True)
class HouseholdLink:
    shared: int
    first_residents: int  # residents of the earlier-wave household
    second_residents: int
    continues: bool


@dataclass(frozen=True)
class HouseholdFacts:
    resident: Mapping[int, int]  # wave -> resident hhid; missing key: none
    links: Mapping[tuple[int, int, int, int], HouseholdLink]  # (wave_a, hhid_a, wave_b, hhid_b), wave_a < wave_b
```

A pair of existing households with no entry in `links` shares nobody and doesn't continue. `language` stays pure: `continues` is computed by `households` (§3.1) or SQL (§9), never by the evaluator.

### 2.6 `@previous` and `define`

`@previous` is the wave before the one a concept definition is read in. It exists so that a flag concept can say "since the previous wave" (`marital_status@previous != married and marital_status = married`), and it is the only phase 6 addition to derived concept definitions besides the relational nodes.

- **Where:** readings and `moved`/`household@` arguments in derived concept definitions (phase 5 §5), never in rules or binders.
- **Grounding:** when a definition is planned for wave *w* ≥ 2, `PreviousWave` becomes `FixedWave(w - 1)`.
- **Inference:** a definition reading concept *c* `@previous` is collected only in waves *w* where *c* is collected in *w − 1*; one with `moved(previous, …)` or `household@previous` only in waves 2–4. Wave 1 is therefore `not_collected` for every event that compares with the previous wave.
- **Gaps** behave as phase 5's `->`: a person with no record in the previous wave makes the comparison UNKNOWN.

Phase 5 reads "wave variables are not allowed in definitions" together with "flags may contain quantifiers"; this design takes it to mean a *free* variable is an error and variables bound by a quantifier inside the flag are allowed.

**`define` does not ship** (ADR 0016). Every use the plan gave for it is covered: life events are flag concepts with `@previous`; `moved(a, b)` is built in; a reusable named condition is a flag concept (phase 5). A parameterised macro would add a second named-rule entity, a store, inlining, its own invalidation and catalogue, for no case these don't cover. `define` stays reserved. If it ships later, its call document is `{"kind": "apply", "rule": …, "waves": […]}`: phase 5 §1.7 proposed kind `call`, which collides with the value kind `call` (`round`, `min`, …) in the shared kind namespace.

### 2.7 JSON documents (additive, ADR 0008)

```json
{"kind": "in", "concept": "employment_status", "states": ["employed"], "at": 2, "of": "mother"}
{"kind": "reading", "concept": "age", "at": "view", "of": "partner"}
{"kind": "moved", "first": {"var": "a"}, "second": {"var": "b"}}
{"kind": "overlap", "first": {"at": {"var": "a"}}, "second": {"at": {"var": "b"}}}
```

- `of` is written last and only when set; documents without it parse exactly as before.
- `AT` gains `"previous"`. A household wave (`first`, `second`, `at` inside overlap) is `"view"`, a wave number, `{"var": "a"}` or `"previous"`.
- `moved` is a predicate kind, `overlap` a value kind; a kind in the wrong position is a `PredicateDocumentError` (phase 5 rule).

### 2.8 Fixture rows (`tests/fixtures/rule_language_cases.json`, added by P6-4)

| section | text | compact | readable |
|---|---|---|---|
| expressions | `mother.employment_status@2 = employed` | `mother.employment_status:employed@2` | the input |
| expressions | `mother.age > 40` | `!mother.age:..40` | the input |
| expressions | `partner.highest_education is missing(no_relative)` | `partner.highest_education:missing(no_relative)` | the input |
| expressions | `exists waves a -> b: moved(a, b)` | `exists waves a->b:moved(a,b)` | the input |
| expressions | `exists waves a < b: resident_overlap(household@a, household@b) < 0.5` | `exists waves a<b:resident_overlap(household@a,household@b)<0.5` | the input |
| expressions | `not moved(1, 4)` | `!moved(1,4)` | the input |
| definitions | `moved(previous, view)` | — | `moved(previous, view)` |
| definitions | `marital_status@previous != married and marital_status = married` | — | the input |
| invalid | `mother.mother.age = 3` | span 7–13, "a relative's relative can't be read; write mother.age" | |
| invalid | `moved(a)` | span 0–8, "moved needs two waves: moved(a, b)" | |
| invalid | `resident_overlap(household@1, age)` | span 30–33, "expected household or household@wave, found 'age'" | |
| checks | `marital_status@previous = married` (as a rule) | error "previous is for concept definitions; …" with its path | |
| checks | `moved(2, 2)` | warning "moved(2, 2) compares a household with itself and is always false" | |
| evaluation | the §2.3 tables, with `households` facts in the case | | |

P6-4 fixes exact spans and line-broken readable texts from these rows; the messages above are binding.

---

## 3. "Moved"

### 3.1 Definition

For households *h1* in wave *a* and *h2* in wave *b* (*a* < *b*), with shared residents counted over `r_pres = 1` roster rows:

- *h2* is *h1*'s **best successor** in *b*: it shares the most residents with *h1* (ties: lower hhid);
- *h1* is *h2*'s **best predecessor** in *a*: the same, the other way;
- *h2* **continues** *h1* when both hold.

A person **moved** between *a* and *b* when their resident household in *b* doesn't continue their household in *a*. The pure definition is `households.domain.continuity.continuing(links) -> frozenset[tuple[int, int, int, int]]` (§6.1); SQL implements it (§9.1) and an adapter test proves the two agree on every pair of the real file.

### 3.2 Candidates measured

People resident in both of two adjacent waves: 27,350 (waves 1→2), 31,108 (2→3), 32,892 (3→4); 91,350 pairs in all.

| definition | 1→2 | 2→3 | 3→4 | total |
|---|---|---|---|---|
| M1 share of the origin household found in the destination < 0.5 (the plan's `resident_overlap < 0.5`) | 2,215 | 2,743 | 3,743 | 8,701 |
| M2 both shares < 0.5 | 402 | 535 | 1,052 | 1,989 |
| M3 Jaccard overlap < 0.5 | 3,404 | 4,395 | 6,172 | 13,971 |
| **M4 not a continuation (mutual best match)** | **2,199** | **2,823** | **3,583** | **8,605** |
| M5 the person is the only shared resident | 3,047 | 4,143 | 5,413 | 12,603 |

**Against self-reports.** Wave 4 adults answered "In which year did you move here?" (`a_moveyr`, 9,035 answers). Among pairs 3→4 with an answer, a year from 2013 on is a reported move after the wave 3 fieldwork (2012); a year up to 2011 is a reported stay.

| definition | flagged among 1,929 reported movers | flagged among 4,738 reported stayers | precision |
|---|---|---|---|
| M1 | 976 | 417 | 70.1% |
| M2 | 271 | 108 | 71.5% |
| M3 | 1,253 | 840 | 59.9% |
| **M4** | **966** | **400** | **70.7%** |
| M5 | 1,239 | 908 | 57.7% |

**Why M4.**

- **It matches the household view.** The network (§6) draws exactly these continuation links, so a person shown as "moved" has left the household's continuing line on the household page too.
- **It handles one-person households.** Under M1 a person living alone always has an origin share of 1, so they never move, even when they join another household (1,189–2,407 one-person origins per wave pair). Under M4 they moved unless the household they joined has them as its best predecessor.
- **It has no threshold** to defend, and precision is as good as M1's with fewer stayers flagged. M2 is precise but misses six people in seven.

**What it can't see.** About half of self-reported movers (963 of 1,929) moved with their whole household: the composition continues, so no composition-based definition catches them. The event and the function are titled "moved to another household", never "moved house". About 8% of reported stayers are flagged, typically when a larger group joined them and their own household is not the joined household's best predecessor. A dwelling-relocation event from the move-year questions is a finding (end of document).

### 3.3 Head change and roster-only cases

- **Head change doesn't define a move.** Among 65,502 continuing pairs whose households each have exactly one resident head, the head's pid changed in 22,856 (35%): headship is re-reported each wave and often passes between spouses. Counting it would mark a third of stayers as movers.
- **Roster-only cases are UNKNOWN.** Pairs where the person has a record in both waves but is resident in only one or neither: 8,358 resident then not, 860 not then resident, 4,460 neither. Their household is unknown, so `moved` is UNKNOWN (Kleene), never TRUE.
- **Deceased** people have no resident household, so `moved` into a wave after death is UNKNOWN.

### 3.4 Non-adjacent pairs

`moved(a, b)` uses the direct overlap of waves *a* and *b*, not a chain through the waves between, so a household skipped in one wave still continues. Counts (people resident in both waves, moved): 1→3 3,715 of 26,747; 1→4 5,406 of 26,015; 2→4 4,737 of 29,433. Continuation links: 25,018 of 32,100 adjacent links, 15,387 of 22,343 two-wave links, 7,025 of 11,612 three-wave links.

---

## 4. Relation concepts and enrolment (`concepts`)

### 4.1 Relation concepts

A curated concept may declare `relation = "mother" | "father" | "partner"` instead of bindings. Its values are computed from the household graph, not from a column.

```toml
[[concept]]
key = "mother_coresidence"
title = "Co-residence with mother"
entity = "person"
kind = "category"
relation = "mother"
states = [
  { key = "co_resident", label = "Lives with mother" },
  { key = "in_other_household", label = "Mother in another household" },
  { key = "absent", label = "Mother lives elsewhere" },
  { key = "deceased", label = "Mother deceased" },
]
```

`father_coresidence` is the same with "father". `partner_coresidence` adds `{ key = "no_partner", label = "No partner" }`.

**States**, for a person and wave *w*:

| case | value |
|---|---|
| the person is not resident in *w* (no record, or a non-resident record) | missing, `no_record` |
| linked relative resident in the person's household in *w* | `co_resident` |
| linked relative resident in another household in *w* | `in_other_household` |
| linked relative's outcome in *w* is `deceased_this_wave`, `deceased_prior_wave` or `household_deceased` | `deceased` |
| linked relative otherwise (no record, or not resident anywhere) | `absent` |
| no linked relative; roster code 77 (partner: 66 or 77) on the person's resident row | `absent` |
| no linked relative; roster code 44 | `deceased` |
| partner only: roster code 0 | `no_partner` |
| anything else, including NULL | missing, `missing_code` |

Measured state counts per wave (waves 1 / 2 / 3 / 4):

| `mother_coresidence` | | `partner_coresidence` | |
|---|---|---|---|
| co_resident | 12,261 / 15,052 / 16,109 / 17,537 | co_resident | 6,010 / 5,443 / 5,732 / 6,407 |
| in_other_household | 9 / 1,116 / 2,044 / 3,271 | in_other_household | 3 / 197 / 188 / 207 |
| absent | 7,904 / 8,686 / 7,852 / 8,008 | absent | 2,823 / 1,449 / 2,517 / 3,471 |
| deceased | 7,898 / 6,268 / 8,739 / 10,799 | deceased | 1,512 / 1,026 / 1,369 / 2,068 |
| missing (`missing_code`) | 154 / 2,963 / 2,653 / 2,722 | no_partner | 17,819 / 358 / 0 / 12,524 |
| missing (`no_record`) | 2,915 / 1,131 / 5,339 / 10,427 | missing (`missing_code`) | 59 / 25,612 / 27,591 / 17,660 |

**Partner counts follow §2.3's rule** (decided 2026-11-14, after P6-1): a resident row without a partner ID takes it from the person's other roster rows in that wave. The first draft of this table read the resident row only; P6-1 re-measured wave 4 under the rule (90 residents change) and P6-6 re-measured waves 1–3 (wave 1 doesn't change; waves 2 and 3 move by at most 79 and 63 people per state). The partner column now holds the counts under the rule for all four waves; the partner's `no_record` row is the mother's. The mother column is unaffected (P6-1 matched wave 4 exactly; P6-6 matched all four waves).

Waves 2 and 3 barely use the roster's "no spouse" code, which is why partner co-residence is mostly missing there (§2.4's warning; §15).

**Types.** `Concept` gains `relation: Relative | None = None` (keyword-only; bindings are `()` when set). `ValuePlan` gains `relation: Relative | None = None`; `collected` is `bool(sources) or derivation is not None or relation is not None`. The loader rejects a concept with both `relation` and bindings or a definition, and checks the state keys equal `kinship.Coresidence` for that relative (the partner set adds `no_partner`); the check runs as a unit test, because `concepts` doesn't import `kinship`. Waves: 1–4.

**Why concepts, not `lives_with`.** "Lives apart from mother in wave *w*" becomes the chip `mother_coresidence:in_other_household,absent@w`, and the same concept answers "how did children's co-residence with their mother change from wave 1 to wave 4" on the trajectory page, the person timeline and charts. A `lives_with` predicate could only filter. The plan's wording `lives_with(mother)` is dropped from the grammar.

### 4.2 Built-in domains

`domains` gains `Domain.LIFE_EVENTS` ("Life events", "Changes between the previous wave and this one.", the nine event keys in §5.1 order). `Domain.FAMILY` gains `mother_coresidence`, `father_coresidence` and `partner_coresidence` after `marital_status`.

### 4.3 `currently_enrolled` and `skip_null`

```toml
[[concept]]
key = "currently_enrolled"
title = "Currently enrolled in education"
entity = "person"
kind = "category"
note = "Asked of a subset of each questionnaire's respondents; wave 4 asks it per interview year."
states = [ { key = "yes", label = "Enrolled" }, { key = "no", label = "Not enrolled" } ]
```

Codes 1 → `yes`, 2 → `no`; missing `[-9, -8, -5, -3]`, plus `-2` in wave 2. One group, `enrolment`, for every source. Sources in priority order:

| wave | sources |
|---|---|
| 1 | `adult.a_ed08cur`, `child.c_ed08cur`, `proxy.p_ed08cur` |
| 2 | `adult.a_ed10cur`, `child.c_ed10cur`, `proxy.p_ed10cur` |
| 3 | `adult.a_ed12cur`, `child.c_ed12cur`, `proxy.p_ed12cur` |
| 4 | `adult.a_ed14cur` (`skip_null`), `adult.a_ed15cur`, `child.c_ed14cur` (`skip_null`), `child.c_ed15cur`, `proxy.p_ed14cur` (`skip_null`), `proxy.p_ed15cur` |

Wave 4 asks the 2014 interviews `a_ed14cur` and the 2015 interviews `a_ed15cur`; no adult row has both (measured: 3,113 and 7,601 non-NULL values; 16,105 rows have neither, because the question is asked of a subset). Phase 1's rule, "first source with a record wins", would take `a_ed14cur` for every adult and lose the 2015 answers.

**`skip_null`** (a source field, default false): when this source's column is NULL, the record counts as absent and the next source is tried. The validator allows it only when the next source in the binding reads **the same module**, so it can express a question split across columns and nothing else; it never fills a missing answer from another questionnaire. `Source` gains `skip_null: bool = False`; the adapter adds `AND <column> IS NOT NULL` to that source's selection. **Approved by the user on 2026-11-14** under these limits: same module only, and never used to fill a missing answer.

---

## 5. Life events

### 5.1 The library

Nine curated flag concepts in `concepts.toml` (phase 5 §5.6: `definition`, `kind = "category"`, `entity = "person"`, states `yes`/`no`). Counts are people per wave, measured with SQL equivalent to each definition; P6-7's integration test recomputes them through the concept path.

| key | title | definition | wave 2 | wave 3 | wave 4 |
|---|---|---|---|---|---|
| `event_birth` | Born since the previous wave | `age <= 2 and age@previous is missing(no_record)` | 1,566 | 1,564 | 2,389 |
| `event_death` | Died since the previous wave | `interview_outcome = deceased_this_wave` | 876 | 708 | 883 |
| `event_marriage` | Married since the previous wave | `marital_status@previous != married and marital_status = married` | 309 | 570 | 713 |
| `event_separation` | Divorced or separated since the previous wave | `(marital_status@previous in {married, living_with_partner} and marital_status = divorced_separated) or (marital_status@previous = living_with_partner and marital_status = never_married)` | 238 | 262 | 307 |
| `event_moved_household` | Moved to another household since the previous wave | `moved(previous, view)` | 2,199 | 2,823 | 3,583 |
| `event_job_gained` | Started work since the previous wave | `employment_status@previous != employed and employment_status = employed` | 1,134 | 1,942 | 2,674 |
| `event_job_lost` | Stopped work since the previous wave | `employment_status@previous = employed and employment_status != employed` | 1,686 | 1,182 | 1,469 |
| `event_school_entry` | Enrolled since the previous wave | `currently_enrolled@previous = no and currently_enrolled = yes` | 164 | 308 | 276 |
| `event_school_exit` | Left education since the previous wave | `currently_enrolled@previous = yes and currently_enrolled = no` | 1,169 | 1,131 | 1,641 |

Choices behind the definitions:

- **Birth.** "First seen this wave, aged 2 or under" gives 5,519 births; "first seen and born no earlier than the previous wave's first fieldwork year" gives 5,523. The age form needs no wave-year constants. People first seen aged 3 or more (15,764) joined households and are not births.
- **Death** uses the link file's outcome, which records a death once, in the wave after the last interview. It needs no previous reading, so wave 1 is "no" for everyone recorded; the event surfaces show waves 2–4 only.
- **Separation** includes cohabiting then "never married" (174 / 181 / 195): the marital question records an ended cohabitation that way, because the divorced or separated code is about marriages. Married then "never married" (45 / 77 / 36) is inconsistent data and is left out.
- **Marriage** includes cohabiting then married (123 / 221 / 299).
- **Job lost** counts leaving employment for any state, including inactivity; into unemployment alone it is 440 / 497 / 521. The title says "stopped work" to match.
- **School entry** is small because enrolment isn't asked of young children and many adults, so a first entry into school is mostly UNKNOWN (missing at the previous wave). People observed in both waves: 9,709 / 11,371 / 11,531.

All are editable as copies: the concept detail page offers "Copy to my concepts", which opens `/concepts/new?from=<key>` with the definition, kind and title "Copy of …" filled in. Built-ins stay read-only (curated concepts are).

### 5.2 Missing values and waves

Events follow phase 5 §5.3: an UNKNOWN definition gives `incomplete`; wave 1 is `not_collected` for the eight events that read `@previous` or `moved(previous, …)`. A gap in the previous wave makes the event UNKNOWN, never "yes".

### 5.3 Why concepts, not an `events` module

Concepts already flow through every surface the plan asks for: the person timeline (a domain's rows), distributions (counts per cohort), chips (filters), trajectories and compare. A separate events module would duplicate the catalogue, its store for user copies and its invalidation, and would need its own route for each surface. What is event-specific is small and lives with its owners: the domain list (`domains`), the state-count use case (`distributions`), and two frontend components (§12).

### 5.4 Surfaces

- **Person:** an event strip above the timeline: for each wave 2–4, the events whose cell is `yes`, from `GET /people/<pid>/timeline?domain=life_events` (phase 3 endpoint, unchanged).
- **Cohort:** an events table from `GET /distribution/states` (§11.3): rows are events, columns waves 2–4, each cell "count · share of observed". A cell links to the overview with `f=<event>:yes@<wave>` added.
- **Filters:** chips like any category concept: "Married since the previous wave: Yes (W3)". `exists wave w: event_moved_household@w = yes` selects anyone who ever moved.

---

## 6. Household continuity network (`households`)

### 6.1 Model (`households/domain/network.py`, `domain/continuity.py`)

```python
# continuity.py gains
def continuing(links: Iterable[Link]) -> frozenset[tuple[int, int, int, int]]:
    """(from_wave, from_hhid, to_wave, to_hhid) of each link whose households are each other's best match by shared
    residents (ties: lower hhid), computed separately for every pair of waves present in `links` (§3.1)."""


# network.py
@dataclass(frozen=True)
class HouseholdNode:
    wave: int
    hhid: int
    residents: tuple[int, ...]  # resident pids, ascending


@dataclass(frozen=True)
class NetworkLink:
    first: int  # node index, earlier wave
    second: int  # node index, the next wave
    shared: tuple[int, ...]  # pids resident in both, ascending
    continues: bool


@dataclass(frozen=True)
class HouseholdNetwork:
    anchor: int  # node index
    nodes: tuple[HouseholdNode, ...]  # ordered by wave, then hhid
    links: tuple[NetworkLink, ...]  # ordered by (first, second)
    main_line: tuple[int | None, ...]  # four entries: the filmstrip's frame per wave as a node index


def components(links: Iterable[Link]) -> Mapping[tuple[int, int], int]:
    """Component id per household over adjacent-wave links (union-find)."""


def build_network(
    anchor: tuple[int, int],
    members: frozenset[tuple[int, int]],
    residents: Mapping[tuple[int, int], tuple[int, ...]],
    links: Iterable[Link],
) -> HouseholdNetwork:
    """The anchor's component; `main_line` from continuity.main_line over the same links."""
```

- **Nodes:** every household in the anchor's connected component across all four waves, over adjacent-wave links (`household_transitions`). A household with no links is a component of one.
- **Splits and merges** are not stored; the view derives them: a node with two or more outgoing links split, one with two or more incoming links merged.
- **Main line:** phase 3's `main_line` (ADR 0007) is unchanged; the network marks its frames, so the filmstrip and the network agree.

Measured: 38,158 households form 7,312 components; the largest has 21 households, the median 4, the 99th percentile 13; 164 are single households. 4,752 households split (up to 7 successors) and 1,251 merged. No cap or truncation is needed; the API test pins the largest component's size so a rebuilt dataset that changes it is noticed.

### 6.2 Ports and facade

```python
class HouseholdLinks(Protocol):          # gains two methods
    def links(self, wave: int, hhid: int) -> tuple[Link, ...]: ...                       # unchanged
    def all_links(self) -> tuple[Link, ...]: ...                                          # every adjacent link
    def residents(self, households: frozenset[tuple[int, int]]) -> Mapping[tuple[int, int], tuple[int, ...]]: ...


class HouseholdsFacade:
    def filmstrip(self, wave: int, hhid: int) -> tuple[Frame, ...]                       # unchanged
    def network(self, wave: int, hhid: int) -> HouseholdNetwork                          # HouseholdNotFound
```

The facade builds the component index from `all_links()` once per process (32,100 rows; the survey is immutable while the app runs) and reads residents per request (at most 21 households). `create_app(warm=True)` warms it.

### 6.3 View

A "Household over time" panel on the household page, above the filmstrip (§12.2).

---

## 7. Cross-household kinship (`kinship`)

### 7.1 Module

```text
explorer/modules/kinship/
  __init__.py, facade.py
  domain/relatives.py       Coresidence, RelativeLink, coresidence(...), the reference for §4.1
  domain/family.py          FamilyGraph, FamilyNode, FamilyLink, LinkKind, Marriage, Evidence, build_family_graph
                            (moved from explorer/family.py household_family, made pure over roster rows and labels)
  domain/diagram.py         family_dot(graph, urls, focus) -> str and annotate_svg(svg, graph, urls) -> str
                            (family_svg's DOT writing and SVG post-processing)
  domain/layout.py          FamilyLayout, LayoutNode, LayoutLink, family_layout(svg) (moved from explorer/layout.py)
  application/ports.py      RosterReader, RelativesReader, DiagramRenderer
  application/dtos.py       PersonRelatives, WaveRelatives, RelativeEntry
  application/use_cases.py  household_family, household_layout, relatives
explorer/persistence/duckdb/kinship/roster.py, relatives.py
explorer/persistence/graphviz/renderer.py   GraphvizRenderer: runs `dot -Tsvg` (5 s timeout), as family_svg did
explorer/api/kinship.py                     kinship_routes(kinship) -> Blueprint
```

`persistence/` holds every adapter, including this one that runs a program rather than reading data; renaming the package is out of scope.

```python
class Coresidence(StrEnum):
    CO_RESIDENT = 'co_resident'
    IN_OTHER_HOUSEHOLD = 'in_other_household'
    ABSENT = 'absent'
    DECEASED = 'deceased'
    NO_PARTNER = 'no_partner'


@dataclass(frozen=True)
class RelativeLink:
    relative: Relative                    # from language
    pid: int | None                       # linked person, if any
    roster_code: int | None               # r_mthpid / r_fthpid / r_parhpid when it is a code, not an ID
    hhid: int | None                      # the relative's resident household in the wave
    deceased: bool                        # the relative's outcome in the wave is a death outcome
    source: str                           # 'individual_derived.best_mthpid', 'household_membership.r_parhpid', …


def coresidence(person_hhid: int | None, link: RelativeLink | None) -> Coresidence | Literal['no_record', 'missing_code']:
    """§4.1's table. `person_hhid` None: the person isn't resident ('no_record'); `link` None: nothing recorded."""


class RelativesReader(Protocol):
    def relatives(self, pid: int) -> tuple[tuple[int, int | None, tuple[RelativeLink, ...]], ...]:
        """Per wave in which the person has a record: (wave, resident hhid or None, links for mother, father,
        partner; a relation with neither an ID nor a code is omitted)."""


class RosterReader(Protocol):
    def roster(self, wave: int, hhid: int) -> tuple[RosterRow, ...]: ...
    def labels(self, wave: int, module: str, field: str) -> Mapping[int, str]: ...
    def indexed(self, pids: frozenset[int]) -> frozenset[int]: ...   # which pids have a person page


class DiagramRenderer(Protocol):
    def svg(self, dot: str) -> str: ...


class KinshipFacade:
    def relatives(self, pid: int) -> PersonRelatives                        # PersonNotFound
    def household_family(self, wave: int, hhid: int, residents_only: bool) -> FamilyGraph
    def household_layout(self, wave: int, hhid: int, residents_only: bool) -> tuple[FamilyGraph, FamilyLayout]
```

`RosterRow` carries exactly the columns `household_family` reads today. The layout cache (`BoundedCache` in `layout.py`) becomes a facade-level LRU of 256 graphs.

### 7.2 Legacy moved and deleted

- `explorer/family.py` and `explorer/layout.py` are deleted. `app.py`'s filmstrip and household family routes call `KinshipFacade.household_layout`; `protocol.py` imports `FamilyGraph`, `FamilyNode`, `LinkKind`, `Evidence` and `FamilyLayout` from the `explorer.modules.kinship` root (legacy may call module roots).
- `Reading` in `family.py` is renamed `Evidence` in the module, because `Reading` is a language node. The wire payloads keep their field names.
- The lint exemptions for both files are removed; `lint-imports` drops them from the legacy list.
- **Regression:** the filmstrip and household family payloads for a fixed set of households (one per wave, one with a split, one with a self-link note, one with no unique head) are recorded from `main` before the move and compared byte for byte after.

### 7.3 "Family elsewhere" panel

Phase 7's "Family elsewhere" panel ships titled "Parents and partner" (§12.1), because it also shows relatives who live with the person, for context. It meets the acceptance items phase 7 handed over (§6 there): per wave, each linked mother, father and partner, with their household (linking to it) and residency, marked when it differs from the person's; and the rule building blocks for "lives apart from mother in wave *w*", which are `mother_coresidence` (§4.1) and relative readings (§2).

---

## 8. Household cohorts: deferred again

Not built in phase 6 (ADR 0019).

- **No identity across waves.** A household-wave is `(wave, hhid)`, and hhids are disjoint per wave. "The same household" in another wave is a modelling choice (continuation, §3.1), and 4,752 households split. Trajectories and compare, the consumers cohorts exist for, have no defined meaning over household-waves until that choice is made per view.
- **Doubles every scope consumer**, as phase 4 found: charts, members, compare and transitions would each handle two entity kinds.
- **The person side now covers the questions.** "People whose household split" is `moved`, "children apart from their mother" a relation concept, "households that gained a birth" an event among members; household concepts are already read through the person's household.

When someone asks for them, the smallest useful scope is single-wave household cohorts (members `(wave, hhid)`, household concepts, a members table, household distributions), with no trajectories. The reserved `cohort.entity` column still makes it a constraint change plus a member table.

---

## 9. Compilation and cost

### 9.1 SQL fragments (`persistence/duckdb/households/graph.py`)

One module holds the SQL for the household graph; the rules compiler, the derived concept adapter, the relation concept adapter, the network adapter and the kinship adapter use it.

| constant | columns | definition |
|---|---|---|
| `RESIDENT_SQL` | `wave, pid, hhid` | `person_wave` where `is_resident` |
| `LINKS_SQL` | `first_wave, first_hhid, second_wave, second_hhid, shared, first_residents, second_residents, continues` | resident overlap for every pair of waves (`first_wave < second_wave`) from `household_membership` residents, with `continues` as §3.1 (`arg_max` by shared residents, ties lower hhid, both ways) |
| `KIN_SQL` | `wave, pid, relative, kin_pid, roster_code, source` | §2.3 resolution: `best_mthpid`/`best_fthpid`, and partner from the roster ordered by resident row first, then hhid |

**Compiling the new nodes** (`persistence/duckdb/rules/matching.py`, `expressions.py`):

- A relative reading `(c, w, r)` is a CTE over the concept's plan at *w* joined through `KIN_SQL`: `pid` is the person; value and state come from `kin_pid`'s row; the reason is `no_record` when the person has no `person_wave` row in *w*, `no_relative` when `kin_pid` is NULL, else the relative's reason.
- `Moved(x, y)` is a CTE per distinct ground pair: the person's `RESIDENT_SQL` rows at both waves left-joined to `LINKS_SQL`; the value is NULL when either household is absent, else `NOT coalesce(continues, false)`.
- `Overlap` is a value CTE the same way: `shared / first_residents` with the orientation of §2.3, `0` without a link, NULL when a household is absent, `1` when the waves are equal.
- `explain` writes the fragments inline, so "Show SQL" stays runnable in the DuckDB CLI.

The derived concept adapter (`persistence/duckdb/concepts/derived.py`) reuses `expressions.py` for these nodes; a new `persistence/duckdb/concepts/relational.py` produces relation concepts' standard columns (`id, wave, value, state, missing_reason, source, record`, with `value`, `source` and `record` NULL) from `RESIDENT_SQL`, `KIN_SQL` and `link_person_wave`.

### 9.2 Measurements

Read-only on the full file, medians of 5 warm runs, load average about 4 on 14 cores. The rule queries use the join form the compiler will write.

| query | rows | time |
|---|---|---|
| resident overlap for all six wave pairs | 66,055 links | 29 ms |
| continuation (`LINKS_SQL`) for all pairs | 47,430 continuing | 41 ms |
| `exists waves a -> b: moved(a, b)`, view wave 1, fragments inline | 6,643 people | 57 ms |
| the same, view wave 4 | 7,112 people | 59 ms |
| the same over a TEMP table of `LINKS_SQL` | — | 25–28 ms |
| building that TEMP table | — | 53 ms |
| co-residence with mother at wave 4 (both outcomes counted) | 17,537 / 3,271 | 13 ms |
| co-residence with mother in every wave, view wave 1 | 7,710 people | 28 ms |
| `mother.employment_status@4 = employed` | 7,503 people | 7 ms |

A relational node costs about what a concept reading costs (phase 5 §3.3: 15–25 ms each), so phase 5's caps still bound the worst case.

**Decision: no materialised table, no rebuild.** The whole graph costs 41 ms on the fly, and the facade LRUs make repeats free. If a live check's p95 exceeds 1 s because of graph nodes, `scripts/build_dataset.py` gains a `household_link` table (the `LINKS_SQL` result) written into its `.build.duckdb` file and renamed over `nids.duckdb` atomically, as the script already does; `LINKS_SQL` then becomes `SELECT * FROM household_link`. One constant changes; no port, plan or payload does. Whoever finds the p95 owns it.

### 9.3 Event counts

The events table needs nine event concepts at three waves. Each is about two readings (phase 5 measured derived concepts at 29–58 ms per wave), so a cold table costs about 1–1.5 s. `distributions.state_counts` therefore reads each concept once for everyone and caches, per `(key, wave, concepts revision)`, the people in the state and the people observed (LRU of 64 entries; about 27 pairs of pid sets of at most 53k each). A cohort's counts are then set intersections in Python. P6-7 measures the cold and warm times and reports them to the performance audit.

---

## 10. Module ownership

| Module | Owns after phase 6 | Change |
|---|---|---|
| `language` | Phase 5's tree, plus `Relative`, relative-qualified conditions and readings, `Moved`, `HouseholdAt`, `Overlap`, `PreviousWave`, `HouseholdFacts`; their syntax, documents, checks, grounding, evaluation and inference | Additive |
| `rules` | Unchanged role. Validation passes relative readings and household waves to the caps | `PeopleMatcher` unchanged: kin readings use the concept's `(concept, wave)` plan |
| `concepts` | Phase 5's, plus relation concepts (`relation`), `skip_null` sources, `no_relative`, and the seeds of §4–§5 | Loader, plan and validator |
| `domains` | `life_events`; three family rows | Data |
| `distributions` | `state_counts(keys, state, persons)` and its cache | New use case, port method, route |
| `households` | Continuity: main line (phase 3), `continuing`, the network and its component index | Domain, port, facade, route |
| **`kinship`** (new) | Relatives per person and wave, co-residence semantics, the household family graph, its DOT, SVG annotation and layout | Created from legacy `family.py` and `layout.py` |
| `trajectories`, `cohorts`, `views` | Unchanged; relation and event concepts flow through `plan`/`relation` | — |

**Why `kinship` is a module.** ARCHITECTURE anticipated it ("if `households` grows a kinship graph shared by rules, split `kinship` out"). Relatives, co-residence and family graphs have their own vocabulary (relatives, evidence, conflicting IDs, unions) and three consumers (the person panel, the household page's diagrams and filmstrip, relation concepts' reference), while `households` is about a household's identity across waves. Keeping them apart keeps `households` small and gives the legacy move a home. `kinship` imports `language` (for `Relative`) and nothing else; `concepts` does not import `kinship`.

**Why no `events` module:** §5.3.

**Import contracts.** `kinship` joins the "no adapters" list and the "internals only through the root" contract. `persistence.graphviz` may use `subprocess`. Legacy `family` and `layout` leave the legacy list.

---

## 11. API

Conventions as phases 4–5: JSON, snake_case, the error envelope with `code` and `message`, `Cache-Control: no-store` for scoped responses. Unknown people and households answer the existing 404 envelopes.

### 11.1 `GET /people/<pid>/relatives` (`api/kinship.py`)

```json
{"pid": 401234,
 "waves": [
   {"wave": 3, "hhid": 301877,
    "relatives": [
      {"relation": "mother", "pid": 300112, "hhid": 301877, "status": "co_resident", "source": "individual_derived.best_mthpid"},
      {"relation": "father", "pid": null, "hhid": null, "status": "deceased", "source": "household_membership.r_fthpid"},
      {"relation": "partner", "pid": null, "hhid": null, "status": null, "missing": "missing_code", "source": "household_membership.r_parhpid"}]},
   {"wave": 4, "hhid": 402210,
    "relatives": [
      {"relation": "mother", "pid": 300112, "hhid": 401876, "status": "in_other_household", "source": "individual_derived.best_mthpid"}]}]}
```

- One entry per wave in which the person has a record; `hhid` is the resident household or `null`.
- `status` is a `Coresidence` key or `null` with `missing` (`no_record` when the person isn't resident, `missing_code`). A relation with neither an ID nor a roster code is omitted.
- `pid` links only when the relative has a person page (`indexed`); otherwise it is `null` and `source` still names the field.

### 11.2 `GET /households/<wave>/<hhid>/network` (`app.py` household routes, or `api/households.py` if P6-2 moves them)

```json
{"anchor": 0,
 "nodes": [[1, 101011, [101, 102, 103, 104, 105]], [2, 201455, [101, 102, 103, 104]], [2, 203311, [105, 140]]],
 "links": [[0, 1, [101, 102, 103, 104], true], [0, 2, [105], false]],
 "main_line": [0, 1, null, null]}
```

- `nodes`: `[wave, hhid, resident pids]` in model order; `links`: `[first, second, shared pids, continues]`; `main_line`: four node indices or `null`.
- 404 for an unknown household. At most 21 households and about 100 people today.

### 11.3 `GET /distribution/states?c=<key>&c=…&state=yes&<scope>` (`app.py` distribution routes)

```json
{"state": "yes", "size": 31141,
 "rows": [
   {"concept": "event_birth", "waves": [[2, 1566, 28120], [3, 1564, 30411], [4, 2389, 33902]]},
   {"concept": "event_marriage", "waves": [[2, 309, 18750], [3, 570, 19210], [4, 713, 21012]]}]}
```

- `waves`: `[wave, count in state, observed]` for each wave the concept is collected in, ascending; `observed` counts people with any state. The frontend shows waves 2–4 for events.
- The scope parameters are `/members`' (cohort, filters, wave); `size` is the scope's people. Without a scope, everyone. (The example's observed counts are illustrative; counts are as §5.1 for everyone.)
- 1–16 `c` values; each must be a category concept with that state, else 400 `invalid_request` naming it. 404/409 for cohort scope as phase 4.

### 11.4 Unchanged endpoints that carry phase 6

- `POST /rules/check`, `POST /concepts/check`: the new syntax and messages flow through (phase 5 §8).
- `GET /people/<pid>/timeline?domain=life_events`: event rows, unchanged shape.
- `/households/<wave>/<hhid>/filmstrip` and the household family payloads: unchanged shape, served through `kinship`.
- `/metadata`: the new curated concepts (with `definition` for the events) and domains appear automatically.

---

## 12. Frontend

Visual language and primitives from `docs/audits/design-2026-11-13.md` §3: tokens, `Panel`, `DataTable`, `WaveGrid`, `Chip`, `Disclosure`, `Legend`, `EmptyState`. Server Components unless marked.

### 12.1 Person page (`app/people/[pid]/page.tsx`)

- **`EventStrip`** (`features/life-events`), above `PersonTimeline`, in its own `Suspense`: one line per wave 2–4 with events, each a neutral `Chip` linking to the event's concept page: "W3 · Married since the previous wave". Nothing observed: a muted line, "No life events recorded", and a `Disclosure` "How events are defined" listing the nine titles. Data: the timeline endpoint with `domain=life_events`; only `yes` cells are shown.
- **`FamilyElsewhere`** (`features/kinship`), a `Panel` titled "Parents and partner" below the timeline: a `WaveGrid` with rows Mother, Father, Partner and columns W1–W4. A cell shows the status label; a linked relative links to their person page; `in_other_household` adds "Household 401876" linking to it and a 2 px `--accent` inset outline, the "differs from the person's" mark; `absent` and `deceased` are text only; missing cells use the timeline's missing style. A `Legend` explains the outline.

### 12.2 Household page (`app/households/[wave]/[hhid]/page.tsx`)

- **`HouseholdNetwork`** (`features/households`), a `Panel` "Household over time" above the filmstrip: an inline SVG with four columns, W1–W4, headed by the wave labels. Nodes are 120 × 40 px rounded rectangles labelled "Household 201455" and "4 residents", each a link to its household page. The anchor has a 2 px `--accent` outline; main-line nodes have `--accent-wash` fill. Links are curves whose stroke width is 1 px plus 1 px per shared resident, capped at 6 px; continuation links are solid `--ink-2`, others dashed `--ink-3`; each has a `<title>` ("4 residents: 101, 102, 103, 104"). Splits and merges get a "Split" or "Merged" caption under the node in `--text-xs`.
- **Layout** is a pure function, `layoutNetwork(network) -> {nodes: {x, y}[], width, height}`, in `features/households/network-layout.ts`: columns by wave, rows ordered by the barycentre of linked nodes in the previous column (two sweeps, ties by hhid). The SVG's height follows the tallest column.
- **Table view:** a `Disclosure` "Show as table" with a `DataTable` (from, to, shared residents, continues).
- A single-household component shows "This household has no linked households in other waves" and no SVG.

### 12.3 Cohort page and filters

- **`EventTable`** (`features/life-events`) on the cohort page (`app/cohort/page.tsx`), a `Panel` "Life events" in its own `Suspense`: a `DataTable` with rows for the nine events and columns W2, W3, W4; each cell "309 · 1.6%" (count, share of observed), linking to the overview with the cohort scope and `f=<event>:yes@<wave>`. A caption: "Share of members observed in both waves. Events compare each wave with the previous one."
- **Chips:** a relative condition reads "Mother's employment status: Employed (W2)". The chip editor (P4-6) gains a "Whose value" `Select` (Person, Mother, Father, Partner). `moved` and `resident_overlap` show their readable text as the chip label and are edited through "Edit as text".
- **Rule editor** (P5-7): `expectedAt` offers relatives after a value position, `moved` and `resident_overlap` as functions, `household` inside `resident_overlap(`, and `previous` as a wave in definition mode.
- **Concept detail** (P5-8): curated derived concepts get "Copy to my concepts" (`Button` variant secondary, `href="/concepts/new?from=<key>"`); `/concepts/new` reads `from` and prefills.

### 12.4 Features

| feature | contents |
|---|---|
| `features/language` | codec additions (§2.2, §2.7), new `Expectation` option `{kind: "relative"}` |
| `features/life-events` (UI-only) | `api.ts` (Zod for §11.3), `EventStrip`, `EventTable`, `index.ts` |
| `features/kinship` | `api.ts` (Zod for §11.1), `FamilyElsewhere`, `index.ts` |
| `features/households` | `network-layout.ts`, `HouseholdNetwork`, Zod for §11.2 |
| `features/filters`, `features/rules`, `features/concepts` | the chip selector, completions, the copy button |

---

## 13. PR split

All PRs stay at or under 20 production files (tests and fixtures excluded). At most two agents run tests at once (user rule); the orchestrator queues test runs within each wave.

| PR | Scope | Prod files (≈) | Depends on | Wave | Model | Contract |
|---|---|---|---|---|---|---|
| **P6-1** kinship module | `kinship` (§7.1) with family graph, DOT, SVG annotation and layout moved from `family.py`/`layout.py`; `Coresidence` and `coresidence`; DuckDB roster and relatives adapters; Graphviz renderer; `api/kinship.py` (§11.1); `app.py` and `protocol.py` switched; legacy files and exemptions deleted; import contracts; ARCHITECTURE modules table; composition | 17 | — (defines `Relative` in `kinship.domain` for now; P6-4 moves it to `language`) | A (now) | Opus (new module and a legacy rewrite) | §7, §11.1 |
| **P6-2** household network backend | `continuing`, `network.py`, port methods, adapter, facade `network`, component index, warm-up, route (§11.2) | 6 | — | A (now) | Sonnet (types and functions fixed here; copy `continuity.py` and `links.py`) | §6, §11.2 |
| **P6-3** frontend: network and family panel | `features/households` network layout and component, `features/kinship`, household and person pages | 9 | P6-1 and P6-2 payloads (Zod fixtures from §11.1–11.2 until they merge) | A (now) | Sonnet, with an Opus review of the visual result | §11.1–11.2, §12.1–12.2 |
| **P6-4** contracts | `language` nodes and documents (§2.1, §2.7), `match` cases raising `NotImplementedError` for new nodes, `Relative` moved to `language` (kinship re-imports it); `MissingReason.NO_RELATIVE`, `Concept.relation`, `ValuePlan.relation`, `Source.skip_null`; fixture rows (§2.8); ADR index; import contracts | 12 | phase 5 merged (P5-6); P6-1 for the `Relative` move | B, alone | Opus (the seam) | §2.1, §2.7, §2.8, §4.1 types |
| **P6-5** language, both codecs | Python parser, formatters, checks, grounding, evaluator and inference for §2; TypeScript `features/language` parser, formatters and `expectedAt` | 12 | P6-4 | C | Opus | §2 |
| **P6-6** DuckDB relational SQL | `households/graph.py`; compiler for relative readings, `Moved`, `Overlap`; derived adapter for `@previous` and relational nodes; `concepts/relational.py`; `skip_null` in `values.py`; composition | 7 | P6-4; P6-5's evaluator for the final contract-test commit | C | Sonnet, with an Opus review (new SQL shapes; contract tests against the evaluator) | §2.3, §3.1, §4.1, §4.3, §9.1 |
| **P6-7** concepts, events and state counts | loader and validator for `relation` and `skip_null`; `concepts.toml` (`currently_enrolled`, three relation concepts, nine events); `life_events` and family domain rows; `distributions.state_counts`, port, adapter, cache; route (§11.3) | 10 | P6-4; P6-5 and P6-6 for the integration commit (event definitions need the parser and SQL) | C | Sonnet (specified data and one use case) | §4, §5, §9.3, §11.3 |
| **P6-8** frontend: events, chips, completions | `features/life-events`, person and cohort pages, chip "Whose value", completions, copy button | 10 | P6-5's TS codec (types from §2.7 until it merges); P6-7 payload (fixture until it merges); phase 5's P5-7 and P5-8 merged | C | Sonnet | §5.4, §11.3, §12.1, §12.3 |

- **Wave A starts now**, in parallel with phase 5's build: it touches `households`, legacy `family.py`/`layout.py`, `app.py` household routes and the household and person pages, none of which phase 5 changes. P6-1 and P6-2 run Python tests; P6-3 runs vitest after one of them finishes.
- **Wave B** is P6-4 alone, once phase 5 has merged.
- **Wave C** runs four jobs; P6-5 and P6-6 first take the two test slots. P6-6 and P6-7 both touch `composition.py` (trivial conflicts; land P6-6 first).
- **Integration** after wave C: swap fixtures for real payloads, run the shared fixture in both languages, the compiler contract tests, the event counts test and the API tests.

---

## 14. Tests per layer

Run only the focused tests for touched files (user rule). Each PR lists its own.

| Layer | Tests |
|---|---|
| language syntax (P6-5) | Fixture rows of §2.8 in both languages; round trips in both styles; relative prefix lexing (`mother.adult.a_marstt`); reserved words; `@previous` accepted in definitions and rejected in rules |
| language checks, grounding, evaluation (P6-5) | §2.4's errors and warnings with paths; `moved` Kleene table (absent household, equal waves, continuation, symmetry); overlap orientation, zero, equal waves, missing; relative readings `no_record` vs `no_relative`; grounding exactness with `households` facts; inference of waves for `@previous` and `moved(previous, view)` |
| households domain (P6-2) | `continuing`: mutual best, ties by hhid, non-mutual pairs, several wave pairs; `components`; `build_network` ordering, main line indices, single-household component |
| kinship domain (P6-1) | `coresidence` for every row of §4.1; `build_family_graph` notes (self-links, conflicting IDs, no unique head) as today's tests; `family_dot` escaping |
| application (fake ports) | `KinshipFacade.relatives` omission rules and 404; `HouseholdsFacade.network` index built once; `state_counts` cache and intersection with persons, invalid key |
| adapters (real `nids.duckdb`) | `LINKS_SQL.continues` equals `continuing()` over all 66,055 pairs; adjacent continuation count 25,018; moved totals of §3.2 (8,605) and §3.4; relative readings equal the evaluator on known people; relation concept counts equal §4.1's table; `currently_enrolled` wave 4 reads 3,113 adult values from `a_ed14cur` and 7,601 from `a_ed15cur`; `skip_null` validator rejects a cross-module next source; the largest component has 21 households; filmstrip and family payloads byte-equal to the recorded `main` payloads (§7.2) |
| events (P6-7, integration) | each event's per-wave counts through the concept path equal §5.1 (a difference is investigated and the table updated, never the test loosened); `life_events` domain on the timeline |
| API | §11.1–11.3 shapes, 404s, 400 for a non-category or unknown state, cohort scope 404/409; timeline with `domain=life_events` |
| frontend (vitest) | Zod parses the §11 examples; `layoutNetwork` (column order, barycentre sweep, ties, single node); `EventStrip` text; `EventTable` cell text and links; `FamilyElsewhere` cell states; codec fixture rows and completions |
| contract | `scripts/verify_protocol_cache.js` fetches the three new endpoints and validates them |

No end-to-end suite is added.

## 15. Risks

- **Phase 5 isn't built.** Waves B and C build on its contracts. If phase 5 changes a contract while it is built, this document changes first and P6-4 follows.
- **"Moved" misses whole-household relocations** (about half of self-reported movers) and flags about 8% of reported stayers. The titles say "moved to another household", and the concept page states both figures.
- **Partner data is thin in waves 2–3** (26–28k missing a wave); validation warns, and the relation concept shows the missing share.
- **School entry undercounts** first entry into school, because young children aren't asked about enrolment. The event's note says so.
- **Reserved words** (`mother`, `father`, `partner`, `moved`, `household`, `resident_overlap`, `previous`) could collide with future curated keys; the validator rejects them.
- **`skip_null`** could be misread as a fallback. It is limited to the next source in the same module, so it only joins one question split across columns.
- **The family graph move** rewrites legacy code that the household page depends on. Byte-equal payload regressions on chosen households guard it.
- **Event counts on a cold process** take about 1–1.5 s; the cache and `create_app(warm=True)` hide it after the first request. P6-7 measures it.
- **The 35% head-change rate** suggests headship is unstable in the data; nothing in phase 6 relies on it.

## 16. Required doc updates during implementation

- `docs/ARCHITECTURE.md`: a `kinship` row (P6-1); `households` adds "the continuity network" (P6-2); `language` adds the relational nodes and `concepts` adds relation concepts and `skip_null` (P6-4); `family` and `layout` leave the legacy list (P6-1); ADRs 0016–0019 in the index (P6-4).
- `docs/EXPLORER.md`, if it documents filters or the household page: relative conditions, events and the network (P6-8, P6-3).
- `docs/EXPLORER_PLAN.md`: done in this design PR.

## Findings (not done here)

- **Dwelling relocation event** from the move-year questions (`a_moveyr`, `c_moveyr`, `p_moveyr` in waves 1, 3, 4; `a_mvsuby` and siblings in wave 2), which would catch the whole-household moves that "moved to another household" can't.
- **Children elsewhere:** reverse links (people whose mother or father is this person), for the person panel and as relative readings over several people.
- **Widowhood** as a tenth event (159 / 252 / 328 married or cohabiting then widowed).
- **Household head change** as a household event, once someone decides how to treat unstable headship reports.
- **Household split and merge in person rules** (for example `household_split(a, b)`), if users ask for them.
- **Single-wave household cohorts** (§8), when requested.
