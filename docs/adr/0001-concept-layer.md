# 0001 Concept layer with curated definitions in the repo

Date: 2026-11-13 · Status: accepted

## Context

The explorer hard-codes variables in three places: overview `Filters`, domain `Indicator` sources and the employment-only `EmploymentState`. The same idea often comes from different sources in different waves, with different codes. Marital status uses `a_marstt`/`p_marstt` in waves 1–3 and only `best_marstt` has the full codes in wave 4; the wave-4 roster's `r_mar` is a different question. Divorce and separation share one code in every wave. Filters, domains, transitions and rules all need one wave-harmonised definition.

## Decision

- A **concept** is a named variable with its own states (category) or unit and range (number, money), and per-wave bindings: sources in priority order, a code map onto states, and a comparison group.
- Every value is observed or missing with a reason: not collected, no record, missing code, out of range, unmapped.
- **Curated concepts** live in `explorer/concepts.toml`, reviewed in PRs and validated against `variable_dictionary` at startup and in tests. **User concepts** use the same schema and live in sqlite (phase 2).
- **Automatic concepts** are generated on demand for every raw variable, flagged as not harmonised.

## Consequences

- Curation changes appear in git history and are covered by tests; users cannot edit curated concepts in place, only copy them.
- Harmonisation is manual, so only a few dozen concepts are curated; the rest stay automatic and say so.
- Rules can only distinguish what the sources distinguish (for example, `divorced_separated`, not divorced alone).

## Amendment (2026-11-13): automatic concepts

- An automatic concept is keyed `<module>.<column>` by the dictionary's consolidated column name (`adult.a_marstt`) and is generated from `variable_dictionary` on request, never stored. Its entity is the module's; each wave holding the column is bound to that one column, with the module as comparison group. `get_concept` resolves curated keys first.
- Codes whose labels say the answer is missing (`missing`, `refus`, `don't know`, `not applicable`, `not asked`, `dead: no data`) are missing codes.
- **Kind heuristic.** The concept is a category when the column labels at least one non-missing code in some wave and every non-blank value observed in every wave is a code that wave labels; otherwise it is a number. An unlabelled stray code is enough to make a number: `individual_derived.best_gen` is one, because 15 wave-4 records hold an unlabelled `-9`. Money is never inferred.
- Category states are the source codes written as text (`"1"`, `"-2"`), labelled as the most recent wave labels them. Codes whose label differs between waves are listed in the note, beside the flag "Not harmonised: labels may differ across waves."
- Only columns a value plan can read get one: columns of the seven concept modules whose type is numeric. Text columns (other-specify answers) and the `admin` and `household_membership` modules have none.
