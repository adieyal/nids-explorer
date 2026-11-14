---
last_updated: 2026-11-13
status: agreed 2026-11-13
---

# Explorer architecture

Read this before adding or moving code. It adapts a clean-architecture guide written for a larger multi-tenant Django service to a local, single-user, read-only analytical tool: the layering, ports, facades and one-writer rule carry over; tenancy, units of work, a DI container and task queues do not.

## What carries over from that guide, and what does not

| Guide rule | Here | Why |
|---|---|---|
| Business modules with `domain/`, `application/`, `facade.py`, root exports | Kept | Concepts, rules and cohorts are real domain logic that later phases build on |
| Ports in the innermost layer that needs them; adapters implement them | Kept | DuckDB and sqlite stay replaceable and testable with fakes |
| Composition only constructs | Kept, as one `composition.py` | No injector; a function that builds facades at startup is enough |
| One writer per record | Kept | Only the sqlite store is written; each record type has one owning module |
| Adapters make no business decisions | Kept, with the plan/execute split below | SQL must stay mechanical so the rules live in tested Python |
| Import contracts enforced by `import-linter` | Kept | Cheap, catches drift |
| Restaurant scoping on every query | Dropped | Single local user, no tenants |
| Unit-of-work port per use case | Dropped by default | The survey is read-only; each sqlite write is one atomic store operation. Add a unit of work only when a use case writes several records that must commit together |
| Python 3.9, `(str, Enum)` | Dropped | Python ≥3.12; `StrEnum` and `type` aliases are fine |
| Celery, integrations, notifications | N/A | None exist |

## Backend layout

```text
explorer/
  modules/<capability>/
    domain/          vocabulary, invariants, pure calculations, plans
    application/     use cases, ports.py, dtos.py, errors.py
    facade.py        stable entrypoint; a facade class with a from_ports(...) classmethod builds use cases
    __init__.py      exports only what outside callers import
  persistence/
    duckdb/          read-only survey adapters (one subpackage per module)
    sqlite/          user store adapters (saved cohorts, later user concepts, domains, views)
    files/           curated definition loaders (concepts.toml)
    graphviz/        runs Graphviz's `dot` for family diagrams
  api/               Flask JSON routes as Blueprint factories, one file per capability: parse, call facade, serialize,
                     map errors to status
  composition.py     builds adapters and facades from configuration (DB paths)
  __main__.py
```

Dependency direction: `api → module root → application → domain`; `persistence → module root (ports, domain types)`; `composition → modules + persistence`. Domain imports nothing outside the standard library and its own module. Application imports domain and its own ports, never DuckDB, sqlite, Flask or `persistence`.

### Plan in domain, execute in the adapter

Most computation here is set-based over 100k+ rows and must run in DuckDB. To keep rules out of SQL:

- The **domain produces a declarative plan**: for a concept and wave, the ordered sources, code map, missing codes and valid range; for a predicate, a typed, validated AST.
- The **adapter translates the plan into SQL mechanically**. It may not choose sources, decide what counts as missing, or reinterpret codes.
- Adapter tests check that SQL results match the plan's semantics on known records (for example, the marital-status and household-income examples).

### Ports return aggregates; domain computes statistics

A port returns compact facts (value counts, row counts, per-person states). The domain computes the statistic: percentiles with midpoint ties, shares, transition matrices. The formula then lives in one tested place, whichever adapter supplies the counts.

## Modules

A module is created with its first real operation, never as empty scaffolding. Names follow capabilities, not pages.

| Module | Owns | Writes | Created |
|---|---|---|---|
| `language` | The syntax tree of rules and derived concept definitions (predicates, wave references, values, definitions); the rule parser, both text styles (compact `f=` and readable) and the JSON documents; grounding, static checks against concept terms, definition inference and the reference evaluator (ADR 0012); the relational nodes: `Relative` and relative readings, `moved`, resident overlap and `@previous` (ADR 0016). Pure: imports only the standard library | — | Phase 5 |
| `concepts` | Concept definitions, harmonisation, validation, value plans, automatic concepts; derived and user concepts (ADR 0014); relation concepts and `skip_null` sources (ADR 0018); survey weight plans (ADR 0020) | Curated file (read at startup); user concepts in sqlite | Phase 1 |
| `domains` | Domain definitions as lists of concept keys: built-in and user domains | User domains in sqlite from phase 2 | Phase 1 |
| `distributions` | Distribution and sample position of a concept over a population; overview charts and crosstabs from phase 2; weighted variants of both (ADR 0020) | — | Phase 1 |
| `survey` | Variable dictionary, codebooks, coverage, source-field inspection, ID lookup | — | When `/variables`, lookup or source inspection is next touched |
| `people` | Person history, listing and exports over a selection | — | Phase 2 |
| `rules` | Selecting people for a predicate (`matching_people`, later `check` and `explain`); validation against concepts; caches. Re-exports the node types it exported before `language` existed | — | Phase 2 (domain created) |
| `cohorts` | Dynamic and snapshot cohorts, versions, set algebra (ADR 0009) | Cohorts and their versions (sqlite) | Phase 4 |
| `views` | Saved views: named lists of one page's view parameters (ADR 0011) | Saved views (sqlite `saved_view`) | Phase 4 |
| `trajectories` | A cohort followed across waves; states and transitions per concept; one person's timeline over many concepts (ADR 0007); attrition classes and the retained-vs-attrited baseline comparison (ADR 0021) | — | Phase 3; attrition phase 7 |
| `households` | Snapshots, membership, continuity (the main line and the continuity network), a person's households across waves | — | Phase 3 (continuity) |
| `kinship` | A person's mother, father and partner per wave with co-residence; the household family graph, its DOT, SVG annotation and layout (ADR 0019) | — | Phase 6 (moved from legacy `family.py` and `layout.py`) |
| `quality` | Data-quality flag catalogue and its built-in evaluator, until phase 5's engine replaces the evaluator (ADR 0022) | — | Phase 7 |
| `search` | Federated search and ranking over IDs, variables, curated concepts, cohorts and views; writes nothing (ADR 0023) | — | Phase 7 |

`cohorts` and `trajectories` are separate because a definition and its evaluation change independently. `kinship` is apart from `households` because relatives, evidence and family diagrams are a different vocabulary from a household's identity across waves (ADR 0019).

Ask before creating a module not listed here, or moving ownership between modules; update this table in the same change.

### Legacy code

`data.py`, `cohorts.py`, `protocol.py` and `app.py` are legacy. Fix existing behaviour where it lives; add no new rules there. New rules go in a module and legacy code calls its facade. Each phase moves the legacy code it touches into its module and deletes the original in the same PR series.

## Delivery: the JSON API

- Flask stays as a JSON-only API once the HTML interface is retired (phase 0). Routes parse and validate input shape, call one facade, serialize DTOs, and map module errors to HTTP status. No queries or business branching in routes.
- The `/metadata/<sha>` catalogue (see `docs/PROTOCOL_AUDIT.md`) carries immutable definitions: variables, curated concepts, built-in domains. Mutable user data (saved cohorts, user concepts, domains, views) comes from `/session` and page responses.
- The frontend validates every response with Zod. A contract check (extending `scripts/verify_protocol_cache.js`) fetches each endpoint and validates it against the frontend schemas.

## Import contracts

Add `import-linter` as a dev dependency with, per module:

- `explorer.modules.<m>` may not import `explorer.persistence`, `explorer.api`, `explorer.composition`, `flask`, `duckdb` or `sqlite3`.
- `explorer.api` and `explorer.persistence` import module roots only, not `application`, `domain` or `facade` internals.
- Modules import each other through root exports only.
- `language` imports nothing outside the standard library and itself. The `rules` and `concepts` domain layers may import the `language` root: the "domain imports only the standard library and itself" rule gains that one exception, because derived concepts and rules both embed the syntax tree (docs/design/phase5.md §7). `language` has no application layer.

A passing lint is not proof of compliance; reviews still read the code.

## Tests

- Domain: pure unit tests (validation, plans, statistics, AST checks), including empty, missing and boundary inputs.
- Application: use cases with fake ports.
- Adapters: against the real read-only `nids.duckdb` and a temporary sqlite store, proving mapping and plan semantics.
- API: response shape and error mapping for changed endpoints.

## Linting

Tools run together through pre-commit (all hooks are local and use the locked tool versions):

| Tool | Enforces |
|---|---|
| `ruff check`, `ruff format --check` | New code (`explorer/modules/`, `explorer/persistence/`, `explorer/composition.py`, `scripts/lint_architecture.py`, `tests/test_concepts_*.py`, `tests/test_rules_*.py`, `tests/test_lint_architecture.py`): rules E, F, W, I, UP, B, ANN, PGH, RUF and formatting. Legacy code: F and E9 only, not reformatted |
| `mypy` | `strict` flags for `explorer.modules.*`, `explorer.persistence.*`, `explorer.composition`; default mode for legacy |
| `lint-imports` | The import contracts above, plus `facade` above `application` above `domain` inside every module, and no module importing legacy code (`explorer.app`, `data`, `cohorts`, `protocol`) |
| `scripts/lint_architecture.py` | Over `explorer/modules/*`: module root holds only `__init__.py`, `facade.py`, `domain/`, `application/`; dataclasses in `domain/` and `application/dtos.py` are `frozen=True`; `facade.py` has a class with a `from_ports` classmethod; no `typing.Any`, `cast` or `# type: ignore` |
| `eslint` (frontend) | The import boundaries above, `lib/` importing nothing from `features/`, `app/` or `components/`, and no `"use client"` in `app/**/page.tsx` or `layout.tsx` |
| `tsc --noEmit` (frontend) | Types |
| `vitest` (frontend, `npm test`) | Frontend unit tests; the filter codec runs `tests/fixtures/filter_syntax_cases.json`, which `tests/test_rules_syntax_shared.py` runs through the Python parser. `tests/fixtures/rule_language_cases.json` is run by the `tests/test_language_*.py` tests, and by the TypeScript codec from phase 5 P5-2 |

Exemptions policy: every legacy exemption is listed and commented where it lives (`pyproject.toml` for ruff and mypy, `frontend/eslint.config.mjs` for routes and components). They only shrink: delete an entry when its file moves into a module or is fixed, and never add one for new code. New code gets none.

```sh
uv run pre-commit run --all-files   # run every check
uv run pre-commit install           # run the checks on each commit
```

## Frontend

### Principles

- **Routes are files.** Replace the catch-all `app/[[...path]]` and its client-side path matching with App Router segments. A route reads `params` and `searchParams`, calls feature data functions, and renders feature components. Nothing else.
- **Server first.** Pages are Server Components that fetch from Python on the server (via `NIDS_BACKEND_URL`, passing the `cohort` scope in the query). `"use client"` is only for interactive leaves: trajectory canvas, family diagram animation, filter controls, autocomplete.
- **The URL is the state.** Wave, filters, domain, follow-up wave and residency view live in `searchParams`, parsed by typed codecs owned by each feature.
- **Mutations are Server Actions** that call the Python API, then revalidate the affected route.
- **Modular UI.** Code is grouped by feature, mirroring backend modules. Features expose a public `index.ts`; other code imports only that.

### Layout

```text
frontend/
  app/
    layout.tsx                         app shell (top bar, sidebar slot)
    page.tsx                           overview
    cohort/page.tsx
    people/[pid]/page.tsx
    people/[pid]/households/page.tsx
    households/[wave]/[hhid]/page.tsx
    variables/page.tsx
    concepts/page.tsx, concepts/[key]/page.tsx
    cohorts/page.tsx, cohorts/new/page.tsx, cohorts/[id]/page.tsx, cohorts/[id]/edit/page.tsx
    loading.tsx, error.tsx, not-found.tsx   per segment where useful
  features/<feature>/
    api.ts            server-side fetchers + Zod schemas for this feature's endpoints
    params.ts         searchParams codec
    actions.ts        Server Actions, if the feature mutates
    components/       feature components (Server by default; client leaves marked)
    index.ts          public exports
  ui/                 design-system primitives: Button, Card, Stat, Tabs, Table, Chip, Disclosure, Bar
  lib/                backend fetch wrapper (base URL, Zod parse, errors), `cohort` scope helpers, catalogue loader
  styles/tokens.css   colours, spacing, type scale as CSS custom properties
```

Features match backend modules where one exists (`concepts`, `distributions`, `people`, `households`, `cohorts`, `trajectories`, `survey`), plus UI-only features such as `shell` and `search` (the Cmd-K palette).

### Rules

- `app/` imports `features/*/index.ts`, `ui/` and `lib/`. Features import `ui/`, `lib/` and other features' `index.ts` only. `ui/` imports nothing from features. Enforce with ESLint `no-restricted-imports` (ESLint CLI; `next lint` no longer exists in Next 16).
- Styling uses CSS Modules beside each component plus shared tokens. The 2,487-line `globals.css` shrinks as components move; new components add no global selectors.
- The versioned catalogue is fetched server-side; its URL changes when definitions change. The catalogue is cached in memory per version in `lib/backend.ts`, because it exceeds Next's 2 MB fetch cache.
- Zod schemas live with the feature that consumes the endpoint; shared primitives (wave, module, missing reason) live in `lib/`.
- Client components receive server-fetched data as props and fetch only for interaction (autocomplete, in-place pagination).

## Migration order

1. **Phase 0:** retire Flask HTML (`templates/`, `static/`, HTML branches in `app.py`). Switch the frontend to file-based routes, each rendering the existing component, so later work lands in the new structure. Add `import-linter` and the ESLint boundary rules with current exemptions listed.
2. **Phase 1:** `concepts`, `domains` and `distributions` are the first modules built to this design; the concept catalogue page is the first fully server-first feature and the template for the rest. Person domain cards move onto them; legacy `domains.py` is deleted.
3. **Later phases** move the legacy code they touch into its module and feature folder, and remove the matching lint exemptions.

## Decision records

Record decisions whose rationale is not visible in code as ADRs under `docs/adr/`:

- [0001 Concept layer with curated definitions in the repo](adr/0001-concept-layer.md)
- [0002 Plan in the domain, execute in the adapter](adr/0002-plan-in-domain-execute-in-adapter.md)
- [0003 Server-first, modular Next.js frontend over a Flask JSON API](adr/0003-server-first-frontend.md)
- [0004 Predicates over concepts with three-valued logic](adr/0004-predicates-three-valued-logic.md)
- [0005 Trajectory states, binning and the category limit](adr/0005-trajectory-states-and-binning.md)
- [0006 Trajectories send path counts, not per-person paths](adr/0006-trajectory-path-counts.md)
- [0007 Person timeline and household filmstrip](adr/0007-person-timeline-and-household-filmstrip.md)
- [0008 Compound predicates: URL grammar and storage document](adr/0008-compound-predicates-url-and-storage.md)
- [0009 Dynamic and snapshot cohorts, set algebra and versions](adr/0009-dynamic-and-snapshot-cohorts.md)
- [0010 The active cohort and comparison live in the URL, not a cookie](adr/0010-cohort-scope-in-the-url.md)
- [0011 Saved views are stored page parameters, owned by a `views` module](adr/0011-saved-views-as-page-parameters.md)
- [0012 The rule language: one custom grammar, with `f=` as its compact style](adr/0012-rule-language-one-grammar.md)
- [0013 Temporal rules: Kleene quantifiers over waves, compiled by grounding](adr/0013-temporal-rules-semantics-and-compilation.md)
- [0014 Derived concepts: formulas, flags, recodes and bins, served as concepts](adr/0014-derived-concepts.md)
- [0015 No raw SQL escape hatch](adr/0015-no-raw-sql-escape-hatch.md)
- [0016 Relational rules: relative readings, `moved`, resident overlap, and no `define`](adr/0016-relational-rules.md)
- [0017 "Moved" means the household does not continue (mutual best resident overlap)](adr/0017-moved-means-household-does-not-continue.md)
- [0018 Life events and co-residence are curated concepts](adr/0018-life-events-and-coresidence-as-concepts.md)
- [0019 A `kinship` module, the household continuity network, and household cohorts deferred again](adr/0019-kinship-module-household-network-household-cohorts-deferred.md)
- [0020 Survey weights: which weight applies to which view](adr/0020-survey-weights.md)
- [0021 Attrition classes and the retained-versus-attrited comparison](adr/0021-attrition-classes.md)
- [0022 Data-quality flags: rules over reported concepts, with an interim evaluator](adr/0022-data-quality-flags.md)
- [0023 Command palette: one search endpoint with sectioned, class-ranked results](adr/0023-command-palette-search.md)
