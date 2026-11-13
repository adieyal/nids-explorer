# 0007 Dynamic and snapshot cohorts, set algebra and versions

Date: 2026-11-13 · Status: accepted

## Context

Saved cohorts today are frozen person IDs with their selecting filters attached. Phase 4 adds cohorts that re-evaluate a predicate, set operations between cohorts, editing and versions. Three questions were left open: whether the baseline wave belongs to the definition, how edits affect things that reference a cohort, and what happens when a stored definition stops validating. The last one matters because today a saved cohort whose filters no longer validate makes `/cohort` answer 400 for the whole page.

## Decision

- **Two kinds.** A *dynamic* cohort stores `(wave, predicate | None)`, and its members are re-selected from the survey. A *snapshot* stores frozen IDs plus an origin: the definition it came from, or the set operation and its operands. Today's saved cohorts migrate as snapshots, keeping their ids, names and creation times.
- **The baseline wave is part of the definition.** Within a cohort, a `view` wave reference means the cohort's wave, so a cohort is one fixed set of people on every page and at every viewed wave. Pages narrow it with their own filters at the viewed wave.
- **Set algebra produces snapshots.** Union, intersection and difference are binary, resolve each operand's current members, and store the result as a snapshot. Operand names and versions are copied into the origin.
- **Versions.** Changing a definition (the wave, or a dynamic cohort's predicate) appends a version. Renaming does not. Restoring appends a new version that copies an old one. Edits carry `expected_version`. References from URLs are live and always use the current version; responses carry the version number so the UI can show it.
- **Invalid definitions are a state, not an error.** Listing and detail always succeed, with `status: invalid` and the issues. Data endpoints scoped by an invalid cohort answer `409 cohort_invalid` with the issues. The page shows a fix panel and never substitutes the entire dataset. A snapshot never becomes invalid, because its members are frozen.

## Why

- **The baseline wave in the definition.** If the wave were resolved per page, "employed" would mean different people at each viewed wave. The sidebar count would change as the user switched waves, and following a cohort across waves (the cohort's purpose) would be undefined.
- **Snapshots from set algebra.** Under Kleene logic, `A and not B` is not `A \ B`: people for whom B is UNKNOWN fall out of both. Union and intersection do map to OR and AND, but keeping a live expression over other cohorts brings a dependency graph, cycles, and deletion and edit propagation. A snapshot with recorded operands is exact and simple. Users who want a live combination write the OR or AND in the rule editor.
- **Live references, no pinning.** The only things that reference cohorts are URLs and set-operation origins, and origins already copy what they need. Version pinning in URLs can be added later without schema change, because versions are stored.
- **Not 400.** A definition can break through no action of the user's, for example when a curated concept changes. Rejecting the whole page leaves no way to fix it. Silently showing the entire dataset breaks the rule against masking missing data.

## Consequences

- A snapshot of a dynamic cohort, or a migrated cohort, can be turned back into a dynamic cohort through "open rule in filters" and saving.
- Dynamic cohorts cost a selection query per request. An in-process cache keyed by `(cohort id, version)` bounds that, and it must also take the user-concept revision once user concepts exist.
- `cohort.entity` is reserved (`person` only) so household cohorts (phase 6) need no data migration.
