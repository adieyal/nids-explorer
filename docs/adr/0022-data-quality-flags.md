# 0022 Data-quality flags: rules over reported concepts, with an interim evaluator

Date: 2026-11-13 · Status: accepted

## Context

The plan asks for data-quality flags (education going backwards, age jumps, gender changes), written as rules so they can be inspected. Phase 5, designed in parallel, adds temporal rules (`exists waves a < b: …`) but not yet an engine that can evaluate them.

The harmonised columns NIDS supplies are already reconciled:

- `best_gen` never changes within a person;
- `best_dob_y` has one value per person;
- `best_age_yrs` moves by 0–4 years between adjacent waves, consistent with interview timing.

The wave-specific reports differ:

- `best_edu` goes down for 4,055 people, including the documented example, person 314585;
- questionnaire-reported gender (`a_gen`, `c_gen`, `p_gen`) changes for 20 people;
- reported birth year (`a_dob_y`, `c_dob_y`, `p_dob_y`) moves by more than a year for 68.

## Decision

- Three flags: education went down, reported gender changed, reported birth year moved by more than a year. Each is written as a phase-5-style temporal rule; the exact syntax is phase 5's, the semantics are fixed:
  - every pair of waves *a* < *b* is checked, not only adjacent ones;
  - gaps are skipped, never bridged;
  - a pair counts only when both readings are values (and ranked, for education);
  - a person's result is the set of offending wave pairs.
- Education uses a rank over `highest_education` states. Vocational qualifications, "other" and "no higher education" are unranked, because their order relative to school grades is not defined.
- Two new curated concepts read the reported values: `reported_gender` and `reported_birth_year`. The roster's own reports are not used, because a person can have several roster rows in one wave. Roster-based checks wait for phase 6.
- A new `quality` module owns the flag catalogue (titles, descriptions, rule texts) and an interim built-in evaluator. The evaluator computes every flag for everyone once per process, over `ConceptsFacade.values`. When phase 5's engine can evaluate the rules, `quality` delegates to `rules` and the built-in evaluator is deleted.
- Flags surface:
  - on the person timeline, as a strip of raised flags with values, the rule text, and markers on the affected cells;
  - as a count on the overview;
  - on a `/quality` page with counts and people for the current scope.

  Counts are always unweighted. Flags never hide or change recorded values.

## Why

- Rules over harmonised concepts would flag nobody. The reported values are where the inconsistencies are, and where a researcher needs to look.
- A separate module keeps the catalogue stable while phase 5 rewrites `rules`, and gives the evaluator an obvious place to be removed from.
- Precomputing once is safe because the survey and curated concepts don't change while the app runs, and it makes the timeline and cohort counts dictionary lookups.

## Consequences

- Flags can't yet be used as filters. That comes with phase 5, when they become rules.
- The first use after a restart pays for the index (expected 1–2 s); `create_app(warm=True)` moves that cost to startup.
