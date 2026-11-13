# 0016 Relational rules: relative readings, `moved`, resident overlap, and no `define`

Date: 2026-11-13 · Status: accepted

## Context

The plan's level 3 asks for functions over the household and kinship graph: `household@w`, `resident_overlap(h1, h2)`, `moved(a, b)`, `lives_with(relation)`, `mother`, `father`, `partner`. Phase 5 (ADRs 0012–0013) fixed the grammar, the JSON documents, grounding of quantifiers into fixed waves and the caps, and reserved `define` for a parameterised rule library. The plan also listed query cost for graph functions on the full sample as an open risk.

## Decision

- **Additive nodes on phase 5's tree.** A `Relative` (`mother`, `father`, `partner`) may qualify a condition or reading (`mother.employment_status@2 = employed`; document field `of`). `Moved(first, second)` is a predicate and `Overlap(HouseholdAt, HouseholdAt)` a value (`resident_overlap(household@a, household@b)`); `household@w` exists only as its argument.
- **Semantics (Kleene).** A relative's reading is missing with a new reason, `no_relative`, when no relative is linked, and `no_record` when the person has no record. `moved` is UNKNOWN when either wave has no resident household, FALSE for equal waves, and otherwise true when the later household doesn't continue the earlier one (ADR 0017). `resident_overlap` is the share of the first household's residents found in the second.
- **`@previous`**, the wave before the one being read, is allowed only in derived concept definitions, so a flag concept can describe a change since the previous wave. Wave 1 is then not collected.
- **`lives_with` is not a function.** Co-residence is a set of relation concepts (ADR 0018).
- **`define` does not ship.** If it ships later, its call document kind is `apply`: phase 5's proposed `call` collides with the value kind `call`.
- **No materialised table.** The graph is compiled from one SQL fragment module (`persistence/duckdb/households/graph.py`) on the fly.

## Why

- **Relative readings over a wrapper node.** A prefix on the existing conditions keeps chips, the compact `f=` style and the compiler's one-CTE-per-reading shape; it covers "children whose mother is employed" and "partner's education" without a new scoping construct.
- **Flags instead of `define`.** Every use the plan gave for `define` is covered: life events are flag concepts with `@previous`, `moved` is built in, and a named condition is a flag concept (phase 5). A parameterised macro would add a second named-rule entity with its own store, inlining, invalidation and catalogue.
- **Measured** on the full file: continuation links for all six wave pairs take 41 ms; `exists waves a -> b: moved(a, b)` 57–59 ms on the fly and 25–28 ms over a TEMP table; a relative's reading 7 ms; co-residence in every wave 28 ms. Graph nodes cost about what a concept reading does, so phase 5's caps still bound the worst case.

## Consequences

- Seven new reserved words: `mother father partner moved resident_overlap household previous`.
- The cap of 32 readings counts relative readings and household waves.
- If live checks pass 1 s at p95 because of graph nodes, the dataset build adds a `household_link` table (built into a separate file and renamed into place) and one SQL constant changes; no port or payload does.
