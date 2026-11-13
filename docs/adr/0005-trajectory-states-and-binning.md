# 0005 Trajectory states, binning and the category limit

Date: 2026-11-13 · Status: accepted

## Context

Phase 3 generalises the employment-only cohort view (`EmploymentState`, `cohort_history`) to any concept (`docs/EXPLORER_PLAN.md`). Legacy code fixed six states by hand and applied two precedence rules: no `person_wave` row means "no wave evidence", and an individual outcome of 6, 8 or 9 means "deceased", both before employment is read. Any concept now needs the same rules, numbers need bins, and the dot diagram cannot show dozens of rows.

## Decision

- **States and precedence.** A person-wave's state is, first match wins: no evidence (no `person_wave` row); deceased (`interview_outcome` reads `household_deceased`, `deceased_this_wave` or `deceased_prior_wave`, the concept form of legacy codes 6, 8, 9); missing (any missing reason, one state, with a per-wave breakdown by reason); else the concept's state or bin. The adapter reports raw observations (evidence, deceased flag, reading) and the domain applies the order, so the rule is tested in Python (ADR 0002).
- **Binning.** `fixed` uses the concept's curated `buckets`. `baseline` uses quintiles of the cohort's baseline-wave values for every wave. `wave` uses quintiles of each wave's own values. The default is `fixed` when buckets exist, else `baseline`. Quintile edges come from nearest-rank percentiles over observed, unweighted values. Edges that coincide are merged in `baseline` mode. In `wave` mode the five groups are kept, so a group can be empty in a wave.
- **Category limit.** At most 8 value states. A category concept with more keeps its 7 most frequent states (summed over the four waves, ties in concept order) and folds the rest into one Other state, which lists its members. Numbers never fold. Fixed binning that would give more than 8 bins is rejected. States empty in every wave are dropped. One request has one state space, shared by the dot diagram, matrix, Sankey and people list.
- **Keys.** Synthetic states are `*other`, `*missing`, `*deceased` and `*no_evidence`. The prefix exists because curated concepts already use `other` as a state key. Bins are keyed by their range text (`2000..<5000`), or `q1`–`q5` in `wave` mode.

## Consequences

- Fixed bins show absolute movement, which for nominal money across four waves spanning 2008–2015 is partly inflation. Baseline quintiles have the same property, relative to the baseline distribution. Wave quintiles show relative mobility, the usual income-mobility reading. That is why all three are offered rather than one.
- Folding by frequency breaks the concept's order for long ordinal lists such as education. The kept states keep their order, and Other is always placed after them.
- Missing is one state, so reasons are visible in counts but not as separate paths. A gap is never counted as a change between two value states.
- Employment now shows strict and discouraged unemployment as separate states, because they are separate concept states. The legacy parity test sums them.
