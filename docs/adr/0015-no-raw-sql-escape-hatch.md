# 0015 No raw SQL escape hatch

Date: 2026-11-13 · Status: accepted

## Context

`docs/EXPLORER_PLAN.md` listed "raw SQL as an escape hatch, read-only" for phase 5, with the open question whether it is safe given the read-only connection.

## Decision

Phase 5 has no raw SQL input. The rule editor shows the generated SQL, with parameters written as literals, so users can copy it and run their own queries in the DuckDB CLI.

## Why

- **The read-only connection is not a sandbox.** Measured on the app's connection (`read_only=True`, DuckDB 2.0.0): `read_csv` and `glob` read arbitrary files, `COPY (…) TO '<file>'` writes them, `INSTALL httpfs` downloads an extension, and `CREATE TEMP TABLE` and `SET threads` succeed. Only writes to the database file and `ATTACH` fail.
- **Locking it down is possible but fragile.** `enable_external_access = false` with `lock_configuration = true` blocks every file and network path and freezes configuration, but DuckDB refuses a second in-process connection to the same file with a different configuration, so it would bind the whole app and every test. Safety would also depend on future DuckDB functions honouring the setting.
- **It breaks the model's guarantees.** Raw SQL bypasses three-valued logic and missing reasons (ADR 0004) and concept harmonisation (ADR 0001). A cohort stored as SQL can't be shown as chips or text, compared, or validated when concepts change.
- **It is an attack surface.** A local HTTP endpoint that runs SQL is reachable by any web page that can make requests to `localhost` (cross-site requests, DNS rebinding).
- **Little is lost.** Every numeric column is an automatic concept, derived concepts cover arithmetic and household aggregates, phase 6 adds relational functions, and "Show SQL" serves the ad hoc case.

## Consequences

- Selections the rule language can't express wait for phase 6 or are done outside the app.
- Hardening the app's connections with `enable_external_access = false` remains a worthwhile, separate change (defence in depth), recorded as a finding.
