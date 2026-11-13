# 0013 Temporal rules: Kleene quantifiers over waves, compiled by grounding

Date: 2026-11-13 · Status: accepted

## Context

ADR 0004 reserved wave variables and quantifiers for phase 5: `exists waves a < b: …`, "in every wave", first and last observed, consecutive. The plan requires that a gap never counts as a state change and that quantifiers over unknowns have precise rules. `docs/EXPLORER_PLAN.md` listed "temporal rules over the full sample may be slow without a materialised long table" as an open risk.

## Decision

- **Nodes.** `Exists` and `Every` bind up to 3 wave variables with order constraints `<`, `<=` and `->` (next wave), over terms that are variables, wave numbers or `view`. Wave references gain `WaveVar` and `ObservedWave` (`@first`, `@last`). A new condition, `Compare`, relates two value expressions (`marital_status@a != marital_status@b`, `household_income@b > household_income@a * 1.5`). `in every wave`, `in any wave` and `in N consecutive waves` are parser sugar.
- **Semantics.** A variable ranges over all four waves, whether or not the person has a record. Exists is the Kleene OR of its body over the satisfying assignments, Every the Kleene AND; an empty domain makes Exists FALSE and Every TRUE. `x@first` is the value in the earliest wave where `x` is observed, else wave 1's missing value; `@last` is symmetric with wave 4. `Compare` is UNKNOWN when either side is missing or divides by zero.
- **Compilation.** The domain grounds quantifiers into And/Or over fixed waves and folds constants; the existing compiler (one CTE per concept and wave, `IS TRUE`) runs the result. Observed readings are a CASE over the four per-wave readings. Limits: 3 variables per quantifier, 4 per rule, 32 distinct readings and 256 ground conditions; 5 s budget for live checks and 30 s otherwise, enforced with `cursor.interrupt()`.
- **No materialised long table** in phase 5.

## Why

- **Gaps.** Under Kleene logic a condition read at a wave with no record is UNKNOWN, so it can never make "changed" or "became" TRUE. `->` then means adjacent survey waves (married, gap, divorced is not a `->` change but is an `a < b` change), which is the distinction users need, and it needs no special case.
- **Grounding** is exact (`evaluate(ground(p)) == evaluate(p)`) because four waves keep assignments small (at most 64 for three variables). It reuses the tested compiler, keeps decisions in the domain (ADR 0002) and needs no new SQL shape beyond observed readings and value comparison.
- **Measured** on the full file, through the real compiler, with the machine under load: typical temporal rules take 70–130 ms (31k people in wave 1, 53k in wave 4), heavy ones with 16 readings or 132 conditions 0.26–0.5 s. Cost grows about 20 ms per distinct reading. A TEMP long table for 5 concepts took about 1 s to build and made one rule 2× faster; it can't cover the 3,000+ automatic concepts, needs invalidation when user concepts change, and isn't visible to other cursors. The facade and cohort caches already make repeat evaluations free.

## Consequences

- People who join late are never TRUE under `every wave` unless the rule allows gaps (`or x@w is missing(no_record)`); validation warns when an `Every` body has no `IsMissing`.
- Rules over many concepts and variables hit the caps and get a validation error naming the count, rather than a slow query.
- A long table can still be added behind `PeopleMatcher` if live checks exceed 1 s at p95, with no contract change.
