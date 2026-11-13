# 0004 Predicates over concepts with three-valued logic

Date: 2026-11-13 · Status: accepted

## Context

Overview filters are a fixed `Filters` record of a few hard-coded variables. Phase 2 lets any concept be a filter, phase 4 adds OR and NOT, phase 5 temporal rules and phase 6 relational rules (`docs/EXPLORER_PLAN.md`). All of them select people by concept values, so they need one predicate structure that later phases extend rather than replace (ADR 0002).

Every concept value is observed or missing with a reason (ADR 0001). Two-valued logic hides non-response: "not employed" written as `not (employment = employed)` would include everyone with no record, and a range over income would silently drop or keep people whose income is missing depending on how the SQL happens to be written.

## Decision

- **Structure.** A predicate is a tree owned by the `rules` module. The full structure is fixed now; each phase builds only its part:
  - phase 2: `and`; `in` (a category concept's state is one of a list); `range` (a number or money concept lies between bounds; the lower bound is inclusive, the upper bound inclusive or exclusive, either bound may be open); `missing` (the value is missing for one of a list of reasons, or any reason when the list is empty);
  - phase 4: `or`, `not` and grouping;
  - phase 5: wave variables `{var}` in wave references, bound by `exists_waves` quantifiers with ordering (`exists waves a < b: …`), plus `in every wave`, first and last observed, consecutive;
  - phase 6: relational nodes over the household and kinship graph (`household@w`, `resident_overlap`, `moved`, `lives_with`, `mother`, `father`, `partner`).
- **Wave references.** Each condition reads its concept at `view` (the wave being viewed, resolved at evaluation), a fixed wave `1`–`4`, or, from phase 5, a wave variable. A filter may target a wave other than the viewed one.
- **Three-valued logic.** A comparison (`in`, `range`) against a missing value is UNKNOWN. `and`, `or` and `not` follow Kleene logic: `and` is FALSE if any child is FALSE, else UNKNOWN if any is UNKNOWN, else TRUE; `or` is the dual; `not` swaps TRUE and FALSE and keeps UNKNOWN. Only TRUE selects a person. `missing` is always TRUE or FALSE, so missing values are selected explicitly, never by accident. A pure Python reference evaluator defines these semantics; every SQL compiler is contract-tested against it.
- **Validation** checks a predicate against the concepts it names and returns errors and warnings instead of raising. Errors: unknown concept, unknown state, `in` on a non-category concept, `range` on a category concept, minimum above maximum, fixed wave outside 1–4, empty `and`, unknown missing reason. Warning: the concept is not bound in a fixed wave, so every value there is missing.
- **URL syntax.** Filters are readable, repeatable `f=` parameters, ANDed: `f=<concept>:<expr>[@<wave>]`, where `<expr>` is `s1,s2` (states), `a..b` (inclusive), `a..<b` (exclusive upper), `..b`, `a..`, `..<b`, `missing` or `missing(r1,r2)`. Numbers are decimals and may be negative. For example `f=employment_status:unemployed_strict,unemployed_discouraged&f=age:13..19&f=household_income:..<5000@2&f=marital_status:missing(no_record)`. Parse errors name the offending text. Formatting a parsed filter reproduces its text whenever the numbers are written canonically; the app always writes them canonically. Legacy filter URLs are translated to this form. Ranges display inclusive by default; chart drill-down sets an exclusive upper bound, shown as `<`.

## Consequences

- "Not employed" (phase 4) excludes people with no record unless the user adds `or missing`; counts may be smaller than a two-valued reading suggests.
- A condition on a wave the concept does not cover matches nobody (or, for `missing`, everyone missing there); validation warns rather than rejects, because the result is still well defined.
- The flat `f=` syntax only expresses an AND of conditions. OR, NOT and temporal rules (phases 4 and 5) need the text syntax or a JSON encoding, still to be decided.
- SQL compilation must reproduce UNKNOWN faithfully, for example by keeping SQL `NULL` for missing values and selecting `IS TRUE`, and is tested against the reference evaluator on the same inputs.
