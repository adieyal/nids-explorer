# 0019 A `kinship` module, the household continuity network, and household cohorts deferred again

Date: 2026-11-13 · Status: accepted

## Context

Phase 6 was to rewrite and move legacy `family.py` and `layout.py`, show household continuity across all four waves with splits and merges (phase 3 kept only the main line, ADR 0007), take over the cross-household kinship graph from phase 7, and scope household cohorts, which phase 4 deferred with the `cohort.entity` column reserved. ARCHITECTURE said to split `kinship` out of `households` if a kinship graph appeared.

## Decision

- **New `kinship` module:** relatives per person and wave (mother and father from `best_mthpid`/`best_fthpid`, partner from the roster's `r_parhpid`, roster codes for absent and deceased relatives), co-residence semantics, and the household family graph with its DOT, SVG annotation and layout, moved from `family.py` and `layout.py`, which are deleted. Graphviz runs behind a port. It serves `GET /people/<pid>/relatives` and the "Parents and partner" panel on the person page.
- **The network stays in `households`:** the connected component of a household over adjacent-wave resident links, with each link marked continuing or not (ADR 0017), and phase 3's main line marked. Served by `GET /households/<wave>/<hhid>/network`.
- **Household cohorts are deferred again.**

## Why

- **Kinship apart from households.** Relatives, conflicting IDs, unions and family diagrams are a different vocabulary from a household's identity across waves, with three consumers (the person panel, household diagrams, relation concepts' reference). Moving the legacy code into `households` would double that module's scope.
- **Whole components fit on screen.** 38,158 households form 7,312 components; the largest has 21 households, the median 4. The view shows the whole component without a cap.
- **Household cohorts lack a cross-wave identity.** Each wave's hhids are disjoint and 4,752 households split, so "the same household" in another wave is a modelling choice per view; trajectories and compare, the consumers cohorts exist for, have no defined meaning over household-waves. Every scope consumer would also have to handle two entity kinds (phase 4's reason). Relation concepts, events and `moved` answer the household questions from the person side.

## Consequences

- `kinship` imports only `language`; `concepts` doesn't import `kinship`, so relation concepts' state keys are pinned by a test.
- The family move is guarded by byte-equal payload regressions on chosen households.
- Single-wave household cohorts (members `(wave, hhid)`, household concepts, no trajectories) are the smallest useful scope when someone asks; `cohort.entity` still makes it a constraint change plus a member table.
