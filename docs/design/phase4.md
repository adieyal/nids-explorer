---
last_updated: 2026-11-13
status: agreed 2026-11-13 (design agent, autonomous delivery)
---

# Phase 4 design: Cohorts v2

This is the build contract for phase 4 of `docs/EXPLORER_PLAN.md`. Implementation PRs build in parallel from the contracts here: node types, URL grammar, JSON shapes, ports, schemas and routes. If a contract has to change, change it in this file first; don't patch it in a running PR.

Read alongside: `docs/ARCHITECTURE.md`, ADR 0004 (three-valued predicates) and the new ADRs 0008–0011.

## Decisions at a glance

| # | Question | Decision | Record |
|---|---|---|---|
| 1 | OR, NOT, grouping | New nodes `Or(children)` and `Not(child)`. Grouping is nesting, with no node of its own. One `f=` value may hold `\|` (or), `;` (and), `!` (not) and `( )`. Top-level `f=` values are still ANDed. Every existing `f=` text parses unchanged | ADR 0008 |
| 2 | Storage encoding of predicates | A JSON document in the fixture's shape (`kind`, camelCase fields). New node kinds in phases 5–6 are additive. The API carries `f=` texts, never the document | ADR 0008 |
| 3 | Cohort kinds | **Dynamic** cohorts store `(wave, predicate)` and are re-evaluated. **Snapshot** cohorts store frozen person IDs plus their origin. Today's saved cohorts migrate as snapshots | ADR 0009 |
| 4 | Is the baseline wave part of the definition? | Yes. In a cohort, `ViewWave` means "the cohort's wave", so a cohort is one fixed set of people whatever wave a page shows | ADR 0009 |
| 5 | Set algebra | Binary union, intersection and difference of saved cohorts. The result is always a snapshot, with the operands recorded. It is never a predicate, because `A and not B` is not a set difference under Kleene logic | ADR 0009 |
| 6 | Editing and versions | Changing the wave or predicate appends a version; renaming does not. Restoring an old version appends a new one. References (URLs) are live: they always use the current version. Edits use optimistic concurrency (`expected_version`) | ADR 0009 |
| 7 | Invalid stored definitions | A cohort has `status: ok \| invalid` plus its issues. Listing and detail always return 200. Data endpoints scoped by an invalid cohort answer `409 cohort_invalid` with the issues, and the page renders a fix panel. Nothing silently falls back to the entire dataset | ADR 0009 |
| 8 | Active cohort | Carried in the URL (`cohort=<id>`, `vs=<id>` for compare). The `nids_cohort` cookie and `/session` are deleted. Server-side fetches just pass the query | ADR 0010 |
| 9 | Saved views | Module `views`. A view is a named list of one page's view parameters (`c=`, `wave=` for the overview), stored and validated with the shared `c=` codec. Applying a view writes those parameters into the URL and keeps `cohort`, `vs` and `f` | ADR 0011 |
| 10 | Compare | Comparable endpoints take `vs=<id>`. The response is the normal one for side A plus a `compare` block with side B, computed on the same axis (bars, buckets, states) taken over A ∪ B. Filters apply to both sides | §5 |
| 11 | Household cohorts | Deferred to phase 6. The schema reserves `entity = 'person'` | §6 |
| 12 | Members | `GET /members`: one paginated, compact endpoint for any scope (cohort, filters, wave). It replaces resending the whole cohort on every page | §7 |
| 13 | Route placement | New Flask routes go in the `explorer/api/` package (Blueprints) that phase 3's PR C creates when it deletes the legacy `explorer/api.py`. Phase 3's trajectory routes receive a `resolve_cohort` callable from `app.py`; P4-4 makes that one function read `cohort=` through `api/scope.py`, so trajectory endpoints get URL scope without changes of their own | §7 |

---

## 1. Predicate AST additions (`rules`)

### 1.1 Node types (Python, `explorer/modules/rules/domain/predicates.py`)

```python
@dataclass(frozen=True)
class Or:
    children: tuple[Predicate, ...]


@dataclass(frozen=True)
class Not:
    child: Predicate


type Condition = InStates | InRange | IsMissing
type Predicate = And | Or | Not | Condition
```

- The semantics are already fixed by ADR 0004 (Kleene). `Or` is TRUE if any child is TRUE, else UNKNOWN if any child is UNKNOWN, else FALSE. `Not` swaps TRUE and FALSE and keeps UNKNOWN. `IsMissing` is never UNKNOWN, so `!x:missing` is exact.
- `readings()`, `evaluate()`, `validate()` and the SQL compiler recurse through `Or` and `Not`. A new helper, `conditions(predicate) -> Iterator[Condition]`, replaces `_concept_keys` in `use_cases.py`.
- Validation adds two errors: "an OR needs at least one condition", and "a rule may hold at most 64 conditions" (counted over `conditions()`).
- The SQL compiler (`persistence/duckdb/rules/matching.py`) writes `Or` as `(c1) OR (c2)` and `Not` as `NOT (c)`. SQL's three-valued `OR` and `NOT` are Kleene's, and selection stays `IS TRUE`. An empty `Or` raises `ValueError`, as an empty `And` does.
- `matching_people(predicate: Predicate | None, view_wave)`: `None` selects everyone with a `person_wave` record in `view_wave`. The facade, the use case and the `PeopleMatcher` port all accept `None`. The adapter then emits the population CTE with no readings and condition `TRUE`. Cohorts need this for "everyone in wave w".

### 1.2 `f=` grammar

One `f=` value is an *expression*. The repeated `f=` values are ANDed, as today.

```
expression  = conjunction *( "|" conjunction )        ; OR, binds loosest
conjunction = term *( ";" term )                      ; AND
term        = "!" term | "(" expression ")" | condition
condition   = <today's syntax: concept ":" expr [ "@" wave ]>
```

- **Precedence:** `!` binds tightest, then `;`, then `|`.
- **Scanning a condition:** a condition runs from the start of the term to the first `|`, `;`, `(` or `)` at its level. A `(` directly after `:missing` is the exception: it opens the reason list and is consumed through the next `)`, or to the end of the text if there is none. Scanning then continues, so `@4` may follow. The condition text then goes to today's `parse_filter` unchanged.
- **Normalisation (the parser does this):** a group holding one term is that term. An `And` directly inside an `And` is spliced into it, and likewise `Or` inside `Or`. `parse_filters(texts)` splices every top-level `And` into the outer `And`, so the result is `And` (or `None`) whose children are never `And`. `!!x` is kept as written.
- **Canonical writing:** `format_filters(and_)` writes one `f=` text per child. Within a text, a compound child of a compound of the other kind is parenthesised (`(a;b)|c`, never `a;b|c`), as is a compound operand of `!` (`!(a|b)`). Conditions are written as today. Formatting a parser result and parsing it again returns an equal predicate.
- **Limits:** nesting (groups plus `!`) is at most 16 deep. Deeper text is a syntax error whose fragment is the 17th opening token.
- **Backward compatibility:** `|`, `;`, `!`, `(` and `)` were invalid in every position where they now have meaning. So every text that parsed before parses to the same condition, and every text that failed still fails with the same fragment (all existing fixture cases stay green). Legacy filter URLs still translate to plain conditions.
- **Errors:** `FilterSyntaxError.text` is the whole `f=` value. For a condition error, `fragment` is what it is today. For a structural error, it is:
  - a term missing after an operator: the operator (`|`, `;`, `!`);
  - a term missing at the start: the operator that follows (`|gender:female` → `|`);
  - an empty group: `()`;
  - an unclosed group: the text from the unclosed `(` to the end;
  - an unmatched `)`: `)`;
  - a stray `(` after a complete term: `(`.
- **Encoding:** browsers percent-encode these characters, as they already encode `:` and `,`. Readability means the decoded text, which the app shows in errors and the "edit as text" field.

### 1.3 JSON document (storage)

`explorer/modules/rules/domain/documents.py` has `to_document(predicate) -> str` and `from_document(text) -> Predicate`. `from_document` raises `PredicateDocumentError(ValueError)` on malformed JSON, an unknown `kind`, missing fields or wrong types. The facade exposes them as `RulesFacade.to_document` and `RulesFacade.from_document`.

```json
{"kind": "and", "children": [P, ...]}
{"kind": "or", "children": [P, ...]}
{"kind": "not", "child": P}
{"kind": "in", "concept": "gender", "states": ["female"], "at": "view"}
{"kind": "range", "concept": "age", "minimum": 13, "maximum": null, "upperInclusive": true, "at": 2}
{"kind": "missing", "concept": "marital_status", "reasons": ["no_record"], "at": "view"}
```

`at` is `"view"` or a wave number. Phase 5 reserves `{"var": "a"}` for wave variables and new `kind`s for quantifiers. Phase 6 reserves new `kind`s for relational nodes. There is no format-version wrapper: changes are additive, and an older build reading a newer kind reports the cohort as invalid (§2.6) rather than crashing. `to_document` writes compact JSON (`separators=(',', ':')`) with keys in the order above.

### 1.4 TypeScript codec (`frontend/features/filters/syntax.ts`)

```ts
export type Condition = InStates | InRange | IsMissing; // was `Filter`; keep `Filter` as an alias until callers move
export type And = { kind: "and"; children: Predicate[] };
export type Or = { kind: "or"; children: Predicate[] };
export type Not = { kind: "not"; child: Predicate };
export type Predicate = And | Or | Not | Condition;

export function parseExpression(text: string): Predicate;              // one f= value, normalised
export function parseFilters(texts: readonly string[]): And | null;   // splices top-level ANDs
export function formatExpression(predicate: Predicate): string;
export function formatFilters(predicate: And): string[];
// parseFilter / formatFilter stay for single conditions.
```

The TS object type is exactly the JSON document, so the fixture's `predicate` structures are TS values. The frontend never reads stored documents; the API sends `f=` texts.

### 1.5 Shared fixture (`tests/fixtures/filter_syntax_cases.json`)

Keep `valid` and `invalid` as they are; both parsers must still pass them. Add two sections. `compound` cases have `{text, canonical: [f= texts], predicate}`, where `predicate` is the JSON document of `parseExpression(text)` (before splitting into `f=` values). `compound_invalid` cases have `{text, fragment}`. Python runs both through `parse_filters`/`format_filters` and `to_document`; TS runs them through `parseExpression`/`formatFilters`.

| text | canonical | predicate (abbreviated) |
|---|---|---|
| `employment_status:employed\|age:..<18` | same | or(in, range) |
| `!marital_status:married` | same | not(in) |
| `!marital_status:married@1` | same | not(in @1) |
| `gender:female;age:13..19` | `gender:female`, `age:13..19` | and(in, range) |
| `(gender:female;age:13..19)\|employment_status:employed` | same | or(and(in, range), in) |
| `gender:female;age:13..19\|employment_status:employed` | `(gender:female;age:13..19)\|employment_status:employed` | or(and(in, range), in) |
| `employment_status:employed\|gender:female;age:13..19` | `employment_status:employed\|(gender:female;age:13..19)` | or(in, and(in, range)) |
| `(gender:female)` | `gender:female` | in |
| `((gender:female\|gender:male))\|race:african` | `gender:female\|gender:male\|race:african` | or(in, in, in) |
| `!(employment_status:employed\|employment_status:unemployed_strict)` | same | not(or(in, in)) |
| `!(gender:female;age:13..19)` | same | not(and(in, range)) |
| `!!gender:female` | same | not(not(in)) |
| `marital_status:missing(no_record)\|marital_status:married` | same | or(missing, in) |
| `!household_income:missing@2` | same | not(missing @2) |
| `(gender:female\|gender:male);(age:..17\|age:65..)` | `gender:female\|gender:male`, `age:..17\|age:65..` | and(or, or) |
| `(adult.a_marstt:1,2\|adult.a_marstt:missing(missing_code));age:20..<30@3` | `adult.a_marstt:1,2\|adult.a_marstt:missing(missing_code)`, `age:20..<30@3` | and(or(in, missing), range @3) |

| invalid text | fragment |
|---|---|
| `gender:female\|` | `\|` |
| `\|gender:female` | `\|` |
| `gender:female\|\|age:13..19` | `\|` |
| `gender:female;` | `;` |
| `;gender:female` | `;` |
| `!` | `!` |
| `()` | `()` |
| `(gender:female` | `(gender:female` |
| `!(gender:female` | `(gender:female` |
| `gender:female)` | `)` |
| `gender:female(age:13..19)` | `(` |
| `(gender:female\|)` | `\|` |
| `gender:Female\|age:13..19` | `Female` |
| `(gender:female\|age:13..19@w2)` | `w2` |
| `(m:missing(no_record)` | `(m:missing(no_record)` |

The nesting limit is tested in each language's unit tests, not in the fixture.

### 1.6 Chip builder (filters feature)

- There is one chip per top-level `f=` value, as today.
- **Editable shape:** a chip is an OR of literals, where a literal is a condition or a negated condition (`[!]c1 | [!]c2 | …`). The editor gets "or…" (add an alternative) and a "not" toggle on each literal.
- **Any other shape** (a nested group, or a negated group) is shown as its labelled text, with an "Edit as text" field. That field accepts any expression, parses it with the TS codec, and shows errors with their fragment. Every predicate stays editable without a general tree editor; the phase 5 text syntax will replace the field.
- `labels.ts` renders `not`, `or` and parentheses with human labels.

---

## 2. The `cohorts` module

### 2.1 Vocabulary

- **Cohort:** a named, saved group of people. It has an id (uuid4 hex), a name (trimmed, 1–80 characters, unique case-insensitively), a kind, an entity (`person` only), a current version number, a baseline `wave` (1–4), and `created`/`updated` timestamps.
- **Dynamic cohort:** its current version holds `(wave, predicate | None)`. Its members are `matching_people(predicate, wave)`, re-evaluated against the survey; `None` means everyone with a record in `wave`. `ViewWave` conditions read the cohort's wave.
- **Snapshot cohort:** frozen, ascending, unique person IDs plus an **origin**:
  - `FromDefinition(wave, predicate | None, source: VersionRef | None)` covers saving the current selection, snapshotting a dynamic cohort, and migrated legacy cohorts.
  - `FromSetOperation(operation, operands: (VersionRef, VersionRef))`.

  `VersionRef` is `(id, name, version)` copied at creation, so the origin still reads correctly after an operand is renamed or deleted. A snapshot's members never change. Its wave is an anchor for pages that follow people from a baseline; changing it changes no members.
- **Version:** a dynamic cohort's `(wave, predicate)`, or a snapshot's `wave` (its version rows store `predicate` as NULL, which means nothing for a snapshot; its rule lives in the origin), with a number, a change type (`created | edited | restored | imported`) and a `from_version` when restored. Version 1 is created with the cohort.

### 2.2 Layering

`domain/` is pure and imports no other module (ARCHITECTURE rule):

- `names.py`: `cohort_name(text) -> str`, which validates and trims and raises `InvalidName`.
- `sets.py`: `combine(operation, a: Sequence[int], b: Sequence[int]) -> tuple[int, ...]`, ascending. `SetOperation` is a `StrEnum` of `union`, `intersection` and `difference` (A \ B).
- `kinds.py`: `CohortKind` (`dynamic`, `snapshot`) and `Change` (`created`, `edited`, `restored`, `imported`).

`application/` imports the `rules` root for `Predicate`, `ValidationReport` and `Issue`:

```python
# ports.py
class PredicateRules(Protocol):            # implemented by RulesFacade
    def validate(self, predicate: Predicate) -> ValidationReport: ...
    def matching_people(self, predicate: Predicate | None, view_wave: int) -> tuple[int, ...]: ...
    def to_document(self, predicate: Predicate) -> str: ...
    def from_document(self, document: str) -> Predicate: ...   # raises PredicateDocumentError

class CohortStore(Protocol):               # implemented by persistence/sqlite/cohorts.py
    def all(self) -> tuple[StoredCohort, ...]: ...               # updated DESC, id
    def get(self, cohort_id: str) -> StoredCohort | None: ...
    def members(self, cohort_id: str) -> tuple[int, ...]: ...    # snapshot members; raises KeyError if not a snapshot
    def add(self, cohort: NewCohort) -> StoredCohort: ...        # raises CohortConflict on a taken name
    def rename(self, cohort_id: str, name: str) -> StoredCohort | None: ...
    def add_version(self, cohort_id: str, expected_version: int, version: NewVersion) -> StoredCohort | None: ...
        # None if the cohort is gone; raises StaleVersion(current) if expected_version is not current
    def versions(self, cohort_id: str) -> tuple[StoredVersion, ...]: ...   # newest first
    def remove(self, cohort_id: str) -> bool: ...

# dtos.py (frozen dataclasses). Predicates cross the store port as JSON documents (str | None).
StoredVersion(version: int, wave: int, predicate: str | None, change: Change, from_version: int | None, created: str)
StoredCohort(id, name, kind: CohortKind, version: int, created: str, updated: str, current: StoredVersion,
             member_count: int | None, origin: StoredOrigin | None)
StoredOrigin = StoredFromDefinition(wave, predicate: str | None, source: VersionRef | None)
             | StoredFromSetOperation(operation: SetOperation, operands: tuple[VersionRef, VersionRef])
NewVersion(wave: int, predicate: str | None, change: Change, from_version: int | None)
NewCohort(name, kind, first: NewVersion, members: tuple[int, ...] | None, origin: StoredOrigin | None)

Definition(wave: int, predicate: Predicate | None)
CohortRef(id: str, name: str, kind: CohortKind, version: int)
CohortSummary(ref: CohortRef, wave: int, updated: str, status: Status, count: int | None)  # count None for dynamic
CohortDetail(ref, wave, created, updated, definition: Definition | None,   # None: unreadable document
             status: Status, issues: tuple[Issue, ...], warnings: tuple[Issue, ...],
             count: int | None, origin: Origin | None)
Origin = FromDefinition(definition: Definition | None, source: VersionRef | None)
       | FromSetOperation(operation, operands)
VersionEntry(version, definition: Definition | None, change, from_version, created)
ResolvedCohort(ref: CohortRef, wave: int, members: frozenset[int], warnings: tuple[Issue, ...])
Status = StrEnum('ok', 'invalid')

# errors.py
CohortNotFound(cohort_id)  ·  CohortInvalid(ref, issues)  ·  CohortConflict(message)
StaleVersion(cohort_id, current: int)  ·  InvalidCohortRequest(message, issues=())
```

The adapter generates ids and timestamps. These are mechanical, not business decisions, so there is no clock or id port.

### 2.3 Facade

```python
class CohortsFacade:
    @classmethod
    def from_ports(cls, *, store: CohortStore, rules: PredicateRules) -> CohortsFacade: ...

    def list(self) -> tuple[CohortSummary, ...]          # validates every cohort (no DuckDB); never raises for one bad row
    def get(self, cohort_id: str) -> CohortDetail          # evaluates count; CohortNotFound
    def resolve(self, cohort_id: str) -> ResolvedCohort    # CohortNotFound, CohortInvalid
    def create(self, name: str, kind: CohortKind, definition: Definition) -> CohortDetail
        # snapshot: members = matching now; origin FromDefinition(source=None). InvalidCohortRequest, CohortConflict
    def update(self, cohort_id: str, expected_version: int, *, name: str | None = None,
               definition: Definition | None = None) -> CohortDetail
        # a name alone: no new version. A definition: appends an `edited` version if it differs.
        # On a snapshot, only the wave may change: a definition carrying a predicate -> InvalidCohortRequest
        # ("a snapshot's members are fixed"). StaleVersion
    def duplicate(self, cohort_id: str, name: str) -> CohortDetail    # same kind; snapshot copies members and origin
    def snapshot(self, cohort_id: str, name: str) -> CohortDetail     # any kind; origin FromDefinition(current, source=ref)
    def combine(self, operation: SetOperation, a: str, b: str, name: str) -> CohortDetail
        # resolves both (CohortInvalid names the bad operand); the result is a snapshot with A's wave
    def delete(self, cohort_id: str) -> None                          # CohortNotFound
    def versions(self, cohort_id: str) -> tuple[VersionEntry, ...]
    def restore(self, cohort_id: str, version: int, expected_version: int) -> CohortDetail   # appends `restored`
```

- **Member resolution** lives in exactly one place, `resolve`. A snapshot reads its members from the store. A dynamic cohort validates, then calls `matching_people`. Resolved dynamic members are kept in an in-process LRU (16 entries) keyed by `(cohort_id, version)` and cleared by any write. The survey and curated concepts don't change while the app runs. When user concepts in sqlite land, the key must also take their revision.
- **Validation on write:** `create` and `update` reject predicates with validation errors (`InvalidCohortRequest` with the issues), so a cohort is valid when saved. It can become invalid later only through concept changes or an unreadable document.

### 2.4 Name and request rules

- Names are trimmed, 1–80 characters, and unique case-insensitively among cohorts (`CohortConflict`).
- The wave is 1–4.
- Set operations need `a != b` (`InvalidCohortRequest`).
- `combine` of two snapshots, a snapshot and a dynamic cohort, or two dynamic cohorts with different waves are all allowed, since operands are resolved to members first.

### 2.5 Delete

Delete is a hard delete; versions and members cascade. A deleted cohort can only be referenced from URLs, which then show the 404 state (§7.4), and from set-operation origins, which keep the operands' copied names. The API reports such an operand as `deleted: true` when its id no longer exists.

### 2.6 Invalid definitions

A cohort is `invalid` when its current predicate document can't be read (`PredicateDocumentError`: issue `{concept: null, message: "This cohort's rule was saved in a format this version cannot read."}`) or when `rules.validate` reports errors (an unknown concept or state, for example, after `concepts.toml` changes). Warnings pass through and don't invalidate.

- `list` and `get` return the cohort with `status: invalid` and its issues; `count` is `null`.
- `resolve` raises `CohortInvalid`, and the API maps it to 409 (§7.4).
- `update` with a valid definition fixes the cohort. `restore` to a version that validates also fixes it.
- Snapshots are never invalid: their members are frozen. Their origin is display-only, and a broken origin rule is shown as text. If the user opens it in the filters, the filters report the errors as they would for any URL.

---

## 3. sqlite schema, migration and adapter

### 3.1 Schema (`PRAGMA user_version = 1`)

```sql
CREATE TABLE cohort (
    id       TEXT PRIMARY KEY,                                     -- uuid4 hex
    name     TEXT NOT NULL COLLATE NOCASE UNIQUE,
    kind     TEXT NOT NULL CHECK (kind IN ('dynamic', 'snapshot')),
    entity   TEXT NOT NULL DEFAULT 'person' CHECK (entity = 'person'),
    version  INTEGER NOT NULL,                                     -- current version number
    created  TEXT NOT NULL,                                        -- ISO 8601 UTC
    updated  TEXT NOT NULL
);
CREATE TABLE cohort_version (
    cohort_id    TEXT NOT NULL REFERENCES cohort(id) ON DELETE CASCADE,
    version      INTEGER NOT NULL,
    wave         INTEGER NOT NULL CHECK (wave BETWEEN 1 AND 4),
    predicate    TEXT,                                             -- rules JSON document; NULL = everyone in wave
    change       TEXT NOT NULL CHECK (change IN ('created', 'edited', 'restored', 'imported')),
    from_version INTEGER,
    created      TEXT NOT NULL,
    PRIMARY KEY (cohort_id, version)
);
CREATE TABLE cohort_snapshot (
    cohort_id    TEXT PRIMARY KEY REFERENCES cohort(id) ON DELETE CASCADE,
    members      TEXT NOT NULL,                                    -- JSON array, ascending unique pids
    member_count INTEGER NOT NULL,
    origin       TEXT NOT NULL                                     -- JSON, see below
);
```

The origin JSON is either `{"kind":"definition","wave":2,"predicate":<document>|null,"source":{"id","name","version"}|null}` or `{"kind":"set","operation":"union","operands":[{"id","name","version"},{"id","name","version"}]}`.

The `domains` table stays as it is; its adapter keeps its own `CREATE TABLE IF NOT EXISTS`. `saved_view` (§4) is likewise created by its own adapter. `user_version` versions only the cohort tables.

### 3.2 Migration from today's `cohorts` table

`explorer/persistence/sqlite/cohort_schema.py: migrate(path, legacy_filters)` runs once from `composition.py`, before any store is built:

1. Read `PRAGMA user_version`. If it is 1, return. If it is above 1, raise `StoreMigrationError` (the app was downgraded).
2. If the legacy `cohorts` table exists and has rows, copy the file to `cohorts.sqlite.pre-v1` (`shutil.copy2`, once, never overwritten).
3. In one `BEGIN IMMEDIATE` transaction:
   - create the three tables;
   - for each legacy row (`id, name, baseline, members, member_count, created`):
     - work out `(wave, f= texts)`. The current format `{"wave": w, "filters": [...]}` is used as is. Older rows hold legacy filter parameters and go through the injected `legacy_filters(fields) -> (wave, texts)`: composition passes `Filters.parse(fields)` and `.predicate_filters()` from legacy `data.py`, because persistence must not import legacy code;
     - parse the texts with `RulesFacade.parse_filters` and encode with `to_document`;
     - insert `cohort` (kind `snapshot`, version 1, the same id and name, `created = updated = legacy created`), `cohort_version` (the wave, `predicate` NULL, change `imported`) and `cohort_snapshot` (members re-sorted and deduplicated, `member_count = len`, origin `definition` with `source: null`);
   - rename `cohorts` to `cohorts_v0`; it is kept, not dropped;
   - set `user_version = 1`.
4. Any exception rolls back and raises `StoreMigrationError` naming the row id. The app refuses to start; data is never partly migrated or silently dropped.

Legacy texts were canonical and validated when saved, so parsing can't fail on syntax. Validation against today's concepts isn't part of migration: snapshots stay usable whatever their origin says. The real store holds one legacy-format row as of 2026-11-13.

### 3.3 Adapter (`explorer/persistence/sqlite/cohorts.py`, `SqliteCohortStore`)

- It follows `SqliteDomainStore`: one connection per operation, commit on success, and `PRAGMA foreign_keys = ON` on every connection. Writes use `BEGIN IMMEDIATE`.
- `add_version` checks `cohort.version = expected_version` and increments it in the same transaction (`UPDATE … WHERE id = ? AND version = ?`; zero rows means stale or gone).
- An `IntegrityError` on the name raises `CohortConflict`.
- It serialises `StoredOrigin` mechanically and never parses predicate documents (that's the use case's job).
- `members` returns the parsed JSON array as a tuple.

---

## 4. Saved views (`views` module)

### 4.1 Model

A view is `(id, name, page, params)`:

- `page` is a `StrEnum`: `overview` now, `transitions` reserved for phase 3, which defines its keys.
- `params` is an ordered tuple of `(key, value)` pairs, restricted to the page's view keys. For the overview, that is `wave` (at most one, 1–4) and `c` (0–12 entries; a single empty `c` means "no charts", as in `withCharts`).
- `cohort`, `vs`, `f`, `page` and `view` are never view keys. A view is a lens, applicable to any cohort and filter set.

### 4.2 The `c=` codec, shared

Python mirrors `frontend/features/charts/params.ts`: `views/domain/charts.py` has `parse_chart(text) -> ChartSpec | None` and `format_chart(spec) -> str` (`<concept>` or `<concept>:by=<concept>`). The new fixture `tests/fixtures/chart_syntax_cases.json` (`{valid: [{text, concept, by}], invalid: [text]}`) is run by `tests/test_views_charts_shared.py` and by `features/charts/params.test.ts`. If chart types or waves are later added to the `c=` syntax, views inherit them through the same codec.

### 4.3 Validation, store and facade

- **On save:** the page and keys are known, values parse, `wave` is in range, and every chart's `concept` and `by` exist (`ConceptLookup.get_concept`). Errors reject the save.
- **On read:** the same checks give `issues`. A view with issues is still listed and applicable; the chart cards show their own errors, as they do for a URL.
- **Store:** `saved_view(id TEXT PRIMARY KEY, name TEXT NOT NULL COLLATE NOCASE UNIQUE, page TEXT NOT NULL, params TEXT NOT NULL /* JSON [[k,v],...] */, created TEXT NOT NULL, updated TEXT NOT NULL)`, created with `CREATE TABLE IF NOT EXISTS` by `persistence/sqlite/views.py`.
- **Facade:** `ViewsFacade.from_ports(store=…, concepts=…)` with `list(page: ViewPage | None)`, `get(id)`, `create(name, page, params)`, `update(id, *, name=None, params=None)` and `delete(id)`. Errors are `ViewNotFound`, `ViewConflict` and `InvalidView(message, issues)`.

### 4.4 URL

- Applying view `V` is a link that keeps `cohort`, `vs` and `f`, replaces the page's view keys with `V.params`, and adds `view=<id>`.
- `view` is a label only; the backend ignores it. The frontend shows "View: <name>", plus "modified" when the URL's view keys differ from `V.params`.
- A URL with `view=<id>` but none of the page's view keys (typed by hand) is redirected by the page to the expanded form.

---

## 5. Compare

### 5.1 Scope

`cohort=<A>` (optional; absent means the entire dataset) and `vs=<B>` (required for compare). Both sides are narrowed by the same `f=` filters and read at the same `wave`. Side A's population is `members(A) ∩ matching(f, wave)`, or `matching(f, wave)` for the entire dataset; side B is the same with B. `vs` equal to `cohort` is allowed and gives identical sides.

### 5.2 The compare envelope (every comparable endpoint)

Without `vs`, the response is unchanged. With `vs`, it is the same response for side A plus:

```json
"compare": {
  "a": {"id": "3f2a…", "name": "Employed teens", "kind": "dynamic", "version": 3},
  "b": {"id": "9c01…", "name": "Rural women", "kind": "snapshot", "version": 1},
  "b_side": { … the population-dependent fields of the response, for side B … }
}
```

- `a` is `null` for the entire dataset.
- Every **axis** (bars, buckets, crosstab headings, states, waves, bins) is computed **once over A ∪ B** and shared, so side A's numbers in compare mode may differ from its numbers alone. For example, it gains zero-count buckets. This is the only change to side A.
- Drill-down `filters` on bars belong to the axis and are not repeated in `b_side`.

### 5.3 Shapes

**`/distribution` (category):** `b_side = {"total": n, "counts": [int per bar], "percents": [number|null per bar], "missing": {reason: n}}`.

**`/distribution` (number, money):** the same, plus `"median": number|null`. Buckets come from `axis(concept, values_A + values_B)`.

**`/distribution?by=` (crosstab):** `b_side = {"total", "cells": [[{"count", "row_percent"}]], "row_totals", "column_totals", "missing"}`, aligned to the shared `rows` and `columns`.

**`/` (overview) summary cards:** `b_side = {"summary": <same object as the top-level summary>}`. The people list is not compared. The `compare` block is a top-level key of the page response, beside `data`.

**Transition views (phase 3 contract):** every transition endpoint accepts `cohort`, `vs`, `f` and `wave` with the meanings above. With `vs`, it returns the envelope:

- the axis (concept states in the concept's order including the explicit deceased and no-evidence states, the wave pair or wave list, and numeric bins) is computed over A ∪ B;
- `b_side` holds side B's matrix, flows, totals and, for dot diagrams, its own people.

Phase 3's design does not name them, so P4-5 fixes them for `/trajectories`, the transition endpoint that draws charts: the axis fields are `concept`, `binning`, `baseline_wave`, `states`, `filters` and `warnings`; `b_side = {"size", "waves", …}` plus the view's own block (`dots`, `matrix` or `flows`) for side B. Side B is the `vs` cohort narrowed by the same filters and followed from side A's baseline wave; bins are taken over both cohorts' people and states from both sides' paths. `/trajectories/people` and `/trajectories.csv` list one cohort's people, like the overview's people list, and are not compared. No other compare rules apply.

**Not compared:** the person page's percentile cards. They place one person within one population, and `vs` is ignored there; showing a person against two populations is a phase 7 candidate.

### 5.4 Module placement

`distributions` gets `compare_distribution(key, wave, persons_a, persons_b, current)` and `compare_crosstab(key, by, wave, persons_a, persons_b, current)`. They count each side with the existing `ValueCounts` port, merge the value counts to build the axis, and return a `Comparison(a: Distribution, b: SideCounts)` DTO, or `CrosstabComparison(a: Crosstab, b: CrosstabSide)` for a crosstab. Routes serialise the DTO into the envelope. `persons_a = None` means the entire dataset. `trajectories` gets `TrajectoriesFacade.compare(key, cohort_a, cohort_b, binning) -> (Trajectory, Trajectory)` on one state space.

---

## 6. Household cohorts: deferred to phase 6

Household cohorts are not built in phase 4. The reasons:

- Predicates select people. A household concept is read through the person's link household in a wave (`PeopleMatcher` contract). Household-wave selection needs a second matcher and a second member identity (`(hhid, wave)`).
- Every scope consumer (charts, members, compare, transitions) would need to handle two entity kinds, which doubles phase 4's surface.
- The selections people actually want ("households that split", "moved") are relational rules, which arrive in phase 6 along with the household graph.

The schema reserves `cohort.entity` (`CHECK (entity = 'person')`), so adding households is a constraint change plus a member table, not a data migration. Move this item to phase 6 in the plan.

---

## 7. API

Conventions:

- JSON bodies; responses carry `Cache-Control: no-store`.
- Errors use the existing envelope, extended with optional fields: `{"error": {"status": 409, "code": "cohort_invalid", "message": "…", "issues": [{"concept": "x", "message": "…"}], "cohort": CohortRef}}`.
- Codes: `invalid_request` (400), `cohort_not_found` (404), `view_not_found` (404), `cohort_invalid` (409), `cohort_stale` (409), `name_taken` (409).
- New routes live in `explorer/api/cohorts.py`, `explorer/api/views.py` and `explorer/api/scope.py` as Blueprint factories (`cohort_routes(cohorts, rules) -> Blueprint`), registered in `create_app`. `explorer/api/` follows the API rules: it imports module roots only, and gets strict ruff and mypy and an import-linter contract.

### 7.1 Shared JSON types

```text
CohortRef     {"id": str, "name": str, "kind": "dynamic"|"snapshot", "version": int}
Issue         {"concept": str|null, "message": str}
CohortSummary {"id","name","kind","version","wave": int,"updated": str,"status": "ok"|"invalid","count": int|null}
CohortDetail  CohortSummary + {"created": str, "issues": [Issue], "warnings": [Issue],
                               "filters": [str]|null,        # dynamic: canonical f= texts; snapshot: null
                               "count": int|null,            # evaluated for dynamic; null when invalid
                               "origin": Origin|null}        # snapshots only
Origin        {"kind":"definition","wave":int,"filters":[str]|null,"source":VersionRefOut|null}
            | {"kind":"set","operation":"union"|"intersection"|"difference","operands":[VersionRefOut,VersionRefOut]}
VersionRefOut {"id","name","version","deleted": bool}
```

In `CohortDetail`, `filters` is `null` only for snapshots or for unreadable documents (status `invalid`). An empty list means everyone in the wave.

### 7.2 Cohort endpoints

| Method and path | Body | Answer |
|---|---|---|
| `GET /cohorts` | — | `{"cohorts": [CohortSummary]}`, newest `updated` first |
| `POST /cohorts` | `{"name", "kind", "wave", "filters": [f=…]}` | 201 `CohortDetail`. 400 with `issues`; 409 `name_taken` |
| `GET /cohorts/<id>` | — | `CohortDetail` (200 even when invalid). 404 |
| `PATCH /cohorts/<id>` | `{"expected_version", "name"?, "wave"?, "filters"?}` | `CohortDetail`. 400, 404, 409 `cohort_stale` or `name_taken` |
| `DELETE /cohorts/<id>` | — | 204. 404 |
| `POST /cohorts/<id>/duplicate` | `{"name"}` | 201 `CohortDetail` |
| `POST /cohorts/<id>/snapshot` | `{"name"}` | 201 `CohortDetail`. 409 `cohort_invalid` |
| `POST /cohorts/combine` | `{"operation", "a", "b", "name"}` | 201 `CohortDetail`. 409 `cohort_invalid` naming the operand |
| `GET /cohorts/<id>/versions` | — | `{"versions": [{"version","wave","filters": [str]\|null,"change","from_version": int\|null,"created"}]}`, newest first |
| `POST /cohorts/<id>/restore` | `{"version", "expected_version"}` | `CohortDetail` |

`filters` in request bodies are parsed with `rules.parse_filters`, so the compound grammar applies. Syntax errors return 400 with an issue carrying the fragment. A wave change in `PATCH` without `filters` keeps the predicate. `filters` in a `PATCH` of a snapshot returns 400.

### 7.3 Members

`GET /members?wave=&cohort=&f=…&page=1&size=50&sort=pid`

```json
{"cohort": CohortRef | null, "wave": 2, "total": 1234, "without_record": 37,
 "page": 1, "pages": 25, "size": 50,
 "columns": ["pid","age","gender","education","employment","hhid","outcome","household_size","household_income"],
 "rows": [[301234, 17, "Female", "Grade 10", "Not economically active", 100245, "Successfully interviewed", 5, 3200.0]]}
```

- **Population:** (cohort members, or everyone) ∩ `matching(f, wave)` ∩ people with a record in `wave`.
- `without_record` counts cohort members with no record in `wave`, independent of `f`; it is 0 without a cohort. The UI states it instead of hiding the gap.
- `wave` defaults to the cohort's wave and is required without a cohort.
- `size` is 0–200. `size=0` returns `rows: []` and `pages: 0`, which the editor uses for its live count.
- Rows are positional arrays in `columns` order. They hold the same fields as the overview person rows, served by legacy `Dataset.people` until a `people` module exists.
- `sort` takes the overview's sort values.
- The cohort page's people table and the cohort detail page use this endpoint. The trajectory canvas data is phase 3's endpoint and is fetched once per cohort version, not per table page.

### 7.4 Scope on data endpoints

- Every endpoint that read `active_cohort()` now reads `cohort=<id>`. That covers `/`, `/distribution`, `/members`, `/cohort`, `/cohort.csv`, `/export`, `/people/<pid>` (percentile population) and the comparable endpoints, which also read `vs=<id>`.
- `api/scope.py` provides `scope(request, cohorts, *, compare=False) -> Scope(a: ResolvedCohort | None, b: ResolvedCohort | None)` and the error handlers (`scope_errors()`, registered app-wide). `b` is read only when `compare` is set, so endpoints that are not comparable ignore `vs`.
- `CohortNotFound` → 404 `cohort_not_found`, with `"cohort": "<id>"` (the string id).
- `CohortInvalid` → 409 `cohort_invalid`, with `"cohort": CohortRef` and `"issues"`.
- Never 400, and never "entire dataset" instead.

### 7.5 Views endpoints

| Method and path | Body | Answer |
|---|---|---|
| `GET /views?page=overview` | — | `{"views": [View]}` |
| `POST /views` | `{"name", "page", "params": [[k, v]]}` | 201 `View`. 400, 409 `name_taken` |
| `PATCH /views/<id>` | `{"name"?, "params"?}` | `View` |
| `DELETE /views/<id>` | — | 204 |

`View = {"id","name","page","params": [[str,str]],"issues": [Issue],"updated"}`.

### 7.6 Deleted

- `/saved-cohorts` (GET and POST) and `/saved-cohorts/activate`.
- `/session`.
- The `cohort_id` parameter and the `nids_cohort` cookie (set and read).
- `active_cohort_id` and `session_revision` in page payloads.

Old `cohort_id=` bookmarks are not translated; there is one user and one legacy cohort.

---

## 8. Frontend

### 8.1 Scope in the URL

`lib/scope.ts` owns the `cohort` and `vs` parameters. It is cross-cutting, so it lives in `lib`, which every feature, the shell and legacy `href()` may import:

```ts
export const COHORT = "cohort", VERSUS = "vs";
export type Scope = { cohort: string | null; vs: string | null };
export function readScope(search: URLSearchParams | Record<string, string | string[] | undefined>): Scope;
export function withScope(target: URLSearchParams, scope: Scope): URLSearchParams; // sets or removes both
```

Every internal link builder (shell navigation, `selectionQuery` in filters, `href()` in `lib/api.ts`, person and household links) carries the scope. Server Components pass the scope to backend paths; there is no cookie forwarding. `lib/backend.ts` parses the extended error envelope into `BackendError` with `code`, `issues` and `cohort` fields.

### 8.2 Features

```text
features/cohorts/
  api.ts          Zod schemas for §7.1–7.3; listCohorts, getCohort, cohortVersions, fetchMembers (server-side)
  actions.ts      Server Actions: createCohort, updateCohort, renameCohort, duplicateCohort, snapshotCohort,
                  combineCohorts, deleteCohort, restoreVersion. Each calls backendSend, then
                  revalidatePath("/", "layout") and redirects where the flow moves page
  components/
    CohortPanel.tsx      sidebar body (server): active cohort name, kind, count, status; links
    CohortSwitcher.tsx   client leaf: selects for active cohort and "compare with"; router.push with withScope
    CohortProblem.tsx    the 404 and 409 states: message, issues, "Edit cohort" and "Clear cohort" links
    CohortList.tsx, CohortCard.tsx, CombineForm.tsx (client leaf)
    CohortDetail.tsx, VersionHistory.tsx, MembersTable.tsx (server; pagination by ?page=)
    CohortEditor.tsx     client leaf: name, kind, wave; reuses FilterChips over the editor page's own URL
  index.ts
features/views/
  api.ts, actions.ts (createView, renameView, updateView, deleteView), components/ViewMenu.tsx (client leaf),
  ViewList.tsx, index.ts
features/filters/   OR/NOT chips and "Edit as text" (§1.6)
features/charts/    compare rendering in ChartCard (both sides on the shared axis); the compare schema in api.ts
```

### 8.3 Routes

| Route | Renders |
|---|---|
| `app/@cohort/[[...path]]/page.tsx` and `app/@cohort/default.tsx` | Parallel-route slot for the sidebar. A Server Component reads `searchParams`, fetches `/cohorts` and the active cohort, and renders `CohortPanel`. `app/layout.tsx` passes the slot to `Shell` |
| `app/cohorts/page.tsx` | List, with counts fetched in parallel per dynamic cohort, and the combine form |
| `app/cohorts/new/page.tsx` | Editor. Its URL is its state (`wave`, `f`), so `FilterChips` work unchanged. The live count comes from `/members?size=0` |
| `app/cohorts/[id]/page.tsx` | Detail: definition (read-only chips) or origin, status and issues, count, versions, actions, members table |
| `app/cohorts/[id]/edit/page.tsx` | Editor. Without `wave` in the URL, it redirects to `?wave=<w>&f=<current filters>` |
| `app/views/page.tsx` | Views list: rename, delete, open (applied to the current scope) |
| `/saved-cohorts` | `next.config` redirect to `/cohorts` |

- "Save selection as cohort" in the sidebar links to `/cohorts/new?wave=<w>&f=…` and replaces legacy `SaveCohort`.
- A snapshot's "Open rule in filters" links to `/?wave=<origin wave>&f=<origin filters>`.
- The cohort-scoped pages catch `BackendError` with `code` `cohort_not_found` or `cohort_invalid` and render `CohortProblem` in the content area. The shell and sidebar still render; the sidebar shows the cohort as invalid with an "Edit" link.
- Legacy client pages (`ExplorerPage`) already send the whole search string through `/api`, so `cohort=` reaches the backend without changes. Their 404 and 409 error display uses the same `CohortProblem` through `features/cohorts` exports.

Visual design is left to the design audit; components here are structural.

---

## 9. Legacy deletion

| Delete | In PR |
|---|---|
| `explorer/saved.py` | P4-4 |
| `app.py`: `resolve_cohort`, `baseline_selection` and the `STORE_PATH` import (the store path moves to composition) | P4-4 |
| `app.py`: the legacy cohort shim, i.e. the `nids_cohort` cookie (`legacy_cohort`, the cookie half of `remember_cohort`), the `cohort_id` parameter, `saved_summaries`/`SavedSummary`, `session_revision`, `/session`, `/saved-cohorts` (GET and POST), `/saved-cohorts/activate`, and `active_cohort_id`/`session_revision` in `render_page` | P4-8 (moved from P4-4) |
| `explorer/protocol.py`: `SavedCohortsData` (it moved here from the deleted legacy `explorer/api.py`) | P4-8 (moved from P4-4) |
| `pyproject.toml`: `explorer.saved` from the "modules do not import legacy code" contract; `saved` from the ruff `extend-exclude`/`per-file-ignores` globs; `saved_trajectories` from the test globs, once that test is rewritten under strict lint as `tests/test_cohorts_routes.py`; and "Optional saved cohort" from the mypy count comment (recount `app`) | P4-4 |
| `frontend/app/saved-cohorts/page.tsx` and its `legacyClientRoutes` entry in `eslint.config.mjs` | P4-8 |
| `features/shell/components/CohortSelector.tsx` and `.module.css`; cohort fields in the shell `Chrome` | P4-8 |
| `components/ui.tsx` `SaveCohort`; its use in `components/cohort.tsx` (replaced by a link) | P4-8 |
| `lib/api.ts`: `savedSchema`, `meta.active_cohort`, `meta.saved_cohorts`, `mutate` (no callers left), `SavedCohortsData` page schema; `lib/protocol.ts`: the session request, its revision cache and `hydrate`'s session merge | P4-8 |

**Deviation, decided 2026-11-13:** P4-4 does not delete the cookie, `cohort_id`, `/session` or the `/saved-cohorts` routes, because the frontend still calls them (the shell's `CohortSelector`, `SaveCohort`, `frontend/proxy.ts`, `app/saved-cohorts`) and `main` must keep working between merges. Until P4-8 they are backed by the cohorts store: `/session` lists snapshot cohorts in the legacy shape (`baseline` holds only the wave; dynamic cohorts are reached by `cohort=` only), a cookie or `cohort_id` names a snapshot, and `cohort=` wins whenever it is present (`cohort=` empty means the entire dataset). Saving a selection while a cohort is active answers 400 instead of intersecting with it, since a selection within a cohort is a set intersection. `/members` and `vs=` read the URL only, never the cookie. P4-8 deletes the shim together with its frontend callers.

The `@/components/ui` and `@/components/cohort` ESLint exemptions stay. Both files still have other legacy content, and phase 3 owns `components/cohort.tsx`.

---

## 10. PR split

All PRs stay at or under 20 production files (tests and fixtures excluded). "Contract" names the section each PR builds against; those sections are frozen for the phase.

| PR | Scope | Prod files (≈) | Depends on | Runs | Contract |
|---|---|---|---|---|---|
| **P4-1** rules: compound predicates | `Or`/`Not`, grammar, documents codec, validation, evaluator, SQL, `matching_people(None)`, TS codec, fixture | 12 | — | Wave 1 | §1 |
| **P4-2** cohorts module and store | `modules/cohorts/*`, `persistence/sqlite/cohorts.py`, `cohort_schema.py` (migration), composition, import-linter contracts, strict lint scope, `ARCHITECTURE.md` (modules table: `views`; ADR index; `explorer/api/`; URL scope instead of cookie) | 14 | P4-1 for wiring only | Wave 1 (fakes for `PredicateRules`; the last commit wires the real `RulesFacade` after P4-1 merges) | §2, §3 |
| **P4-3** views module and routes | `modules/views/*`, `persistence/sqlite/views.py`, `api/views.py`, Blueprint registration, chart fixture, composition | 12 | — | Wave 1 | §4, §7.5 |
| **P4-6** filters: OR/NOT chips | `FilterChips`, `FilterEditor`, compound literal editor, "Edit as text", `labels.ts`, CSS | 6 | P4-1 TS codec | Wave 1 (types from §1.4; rebase on P4-1 before merge) | §1.4, §1.6 |
| **P4-7** cohorts frontend: pages and editor | `lib/scope.ts`, `lib/backend.ts` errors, `features/cohorts` api/actions/components (except the panel and switcher), `/cohorts`, `/cohorts/new`, `/cohorts/[id]`, `/cohorts/[id]/edit` | 19 | P4-4 for integration | Wave 1 (Zod schemas from §7; unit tests on schema fixtures; integration check after P4-4) | §7, §8 |
| **P4-4** cohort API, scope, legacy backend deletion | `api/cohorts.py`, `api/scope.py`, `/members`, scope on data endpoints, error envelope, delete `saved.py`, pyproject exemptions. The cookie, `/session` and `/saved-cohorts` stay, backed by the cohorts store, until P4-8 (§9) | 9 | P4-2 | Wave 2 | §7.1–7.4, §9 |
| **P4-5** compare backend | `distributions` compare use cases and DTO; `vs` on `/distribution` and `/` | 6 | P4-4 (scope) | Wave 2: the module part starts in wave 1; the route commit rebases on P4-4 | §5 |
| **P4-8** shell sidebar, scope in links, legacy frontend and cookie deletion | `@cohort` slot, layout, `CohortPanel`, `CohortSwitcher`, Shell, links carry scope, `lib/api.ts`, `lib/protocol.ts`, `ui.tsx`, `cohort.tsx`, deleted pages, ESLint exemption, redirect; on the backend, the legacy cohort shim in `app.py` and `SavedCohortsData` (§9, §7.6) | 17 | P4-4, P4-7 | Wave 3 | §7.6, §8, §9 |
| **P4-9** views and compare frontend | `features/views`, `/views`, `ViewMenu` on the overview, compare in `ChartCard`/`ChartGrid` and the chart schema | 12 | P4-3, P4-5, P4-8 | Wave 3 | §4.4, §5, §8 |

- **Parallelism:** wave 1 runs five PRs at once: P4-1, P4-2, P4-3, P4-6 and P4-7. P4-1, P4-2 and P4-3 touch disjoint backend files except `composition.py` and `pyproject.toml`, where conflicts are trivial; land P4-1 first, then rebase. P4-6 and P4-7 are frontend-only, with disjoint folders except `features/filters/index.ts`.
- **Shared seam with phase 3:** `app.py` `/cohort` and `/cohort.csv`. P4-4 changes only how they get their population (a `scope()` call replacing `active_cohort()` and `baseline_selection()`). Phase 3's rewrite calls the same `scope()`. Whichever lands second rebases.
- **Models:** P4-2, P4-3 and P4-7 add structure, so use Opus. P4-1's grammar and SQL go to Opus too, being a contract that phase 5 extends. P4-4, P4-5, P4-6, P4-8 and P4-9 are specified here closely enough for Sonnet, with an Opus review on P4-8, which deletes the legacy protocol paths.

---

## 11. Tests per layer

Run only the focused tests for touched files (user rule). Each PR lists its own.

| Layer | Tests |
|---|---|
| rules domain | Fixture (`test_rules_syntax_shared.py`, all four sections); round trip `parse → format → parse`; nesting limit; `to_document`/`from_document` round trip over every fixture predicate; malformed documents (bad JSON, unknown kind, missing field, wrong type); Kleene truth tables for `Or` and `Not` over TRUE, FALSE and UNKNOWN including `!missing`; validation of an empty `Or`, the 64-condition cap, and issues found inside nested nodes |
| rules adapter | `test_rules_matching.py`: for the compound fixture predicates over known records, SQL selection equals the reference evaluator; `matching_people(None, w)` equals all `person_wave` pids in `w` |
| cohorts domain | Names (trim, bounds); `combine` for each operation with overlap, disjoint, empty and duplicate inputs |
| cohorts application (fake store, fake rules) | create dynamic and snapshot; update name alone (no version); update definition (new version; unchanged definition gives no version); stale version; snapshot predicate change rejected; snapshot of dynamic (origin source ref); combine (A's wave; invalid operand named; `a == b` rejected); restore; invalid status from an unreadable document and from validation errors; `list` never raises for one bad row; LRU keyed by version and cleared on write |
| sqlite adapter | Temporary file: CRUD; cascade on delete; `add_version` concurrency; name conflict; migration from a v0 file holding a current-format row and a legacy-parameter row (ids, names, members, created kept; `cohorts_v0` kept; backup written; `user_version` 1; rerun is a no-op; injected failure rolls back and leaves v0 intact); `user_version` above 1 refused |
| views | Chart fixture shared with TS; validation (keys, wave, chart count, unknown concept); sqlite CRUD and name conflict; issues on read after a concept disappears |
| distributions compare | The axis over A ∪ B (buckets cover both sides; zero-count bars kept); side counts equal the single-side counts on the same axis; entire dataset as A |
| API (`tests/test_cohorts_routes.py`, `tests/test_views_routes.py`) | Every endpoint's shape; error envelope codes; `cohort=` scope on `/`, `/distribution` and `/members`; 404 and 409 on data endpoints with an unknown or invalid cohort (made invalid by writing a document naming a missing concept); `vs` envelope on `/distribution` and `/`; `/members` pagination, `size=0` and `without_record`; no `Set-Cookie` anywhere |
| frontend (vitest) | `syntax.test.ts` (all fixture sections); `lib/scope.ts`; `features/cohorts` Zod schemas parsing the JSON examples from §7; chart params with the shared chart fixture; chip shape detection (editable vs text-only) |
| contract | Extend `scripts/verify_protocol_cache.js` to fetch `/cohorts`, `/cohorts/<id>`, `/members` and `/views` and validate them against the Zod schemas |

No end-to-end suite is added; run one only if the user asks.

## Required doc updates during implementation

- `docs/ARCHITECTURE.md` (P4-2):
  - add a `views` row to the modules table (owns saved views; writes `saved_view`; phase 4);
  - change `cohorts` to "dynamic and snapshot cohorts, versions, set algebra";
  - drop "active cohort" from the `cohorts` row (it is URL state now);
  - add `explorer/api/` to the backend layout;
  - replace "forwarding the saved-cohort cookie" with "passing the `cohort` scope in the query";
  - list ADRs 0008–0011.
- `docs/EXPLORER_PLAN.md`: done in this design PR.

## Risks

- **Next 16 parallel route with a root optional catch-all** (`app/@cohort/[[...path]]`). P4-8 checks that it renders on every route, including `/`, `not-found`, and soft navigation between segments. If it doesn't, each page renders `CohortPanel` inside `ShellSidebar` itself. That is a different placement of the same component, not a data fallback.
- **Scope lost by a link that forgets `withScope`.** Without the cookie, a missed link silently shows the entire dataset. Mitigations: one helper, a vitest over the shell's navigation links, and the sidebar always naming the active scope ("Entire dataset" included).
- **Kleene surprises.** "Not employed" excludes people with no record. The chip label for a negated condition reads "not employed (people with no record are excluded)". Set difference is computed on sets, not as `and not`.
- **Dynamic evaluation cost.** Each scoped request without a cache hit runs `matching_people`, and compare does that twice plus a union. The LRU makes this one evaluation per cohort version; the performance audit may change the cache size or add materialisation behind `resolve`.
- **Merge conflicts in `app.py`** with phase 3 at `/cohort`. Kept small by the single `scope()` seam.
- **User data.** Migration keeps a file backup and the renamed legacy table; dropping `cohorts_v0` is left to a later, separately approved change.
- **Phase 5 AST growth.** The document format reserves wave variables and new kinds; a text syntax that can't write a node must say so, never drop it.
