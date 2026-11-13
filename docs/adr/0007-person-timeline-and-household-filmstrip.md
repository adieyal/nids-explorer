# 0007 Person timeline and household filmstrip

Date: 2026-11-13 · Status: accepted

## Context

The person page shows four wave cards (age, outcome, education, household) and then, for one wave at a time, a grid of percentile cards for the chosen domain. Phase 3 asks for a timeline grid (concepts as rows, waves as columns) and leaves open whether it replaces the percentile cards. The household page needs domain cards for household concepts and a four-wave filmstrip of family diagrams. `ARCHITECTURE.md` gives person history to a `people` module and household snapshots and family graphs to `households`.

## Decision

- **Timeline ownership.** The timeline belongs to `trajectories`: one person is a cohort of one, followed across waves for many concepts, with the same evidence and deceased precedence and the same reader. No `people` module is created for it.
- **Replace, keep the card as detail.** The grid replaces the four wave cards and the percentile card grid. A wave that is deceased or has no evidence is one merged column. The percentile card stays as the detail panel for one selected row (`cell=`) at the selected wave. `interview_outcome` and `age` are always the first rows, so the facts the wave cards gave are kept.
- **Filmstrip.** A new `households` module owns continuity: from the viewed household, step one wave at a time, forward and backward, to the linked household sharing the most residents (ties: lower `hhid`). Stop where there is none. Splits and merges are phase 6's continuity network.
- **Family graphs stay where they are.** The filmstrip reuses `family.py`, `layout.py` and the deduplicated snapshot serializer unchanged. They move into `households` (or `kinship`) in phase 6, which rewrites the household graph for relational rules; moving them now would mean migrating them twice.

## Consequences

- A value is never shown in a wave the person is not observed in, so the grid cannot suggest that absence is a zero.
- Seeing the sample context for several concepts at once now takes a click per concept instead of one domain tab.
- `family.py` and its lint exemptions remain through phases 3–5, an explicit exception to "each phase moves the legacy code it touches".
- Household concept rows on the person page read the person's `person_wave` household, as charts do. The legacy card's fallback to a single roster household is dropped, so the detail card matches its row.
