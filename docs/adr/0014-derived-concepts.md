# 0014 Derived concepts: formulas, flags, recodes and bins, served as concepts

Date: 2026-11-13 · Status: accepted

## Context

Phase 5 adds expressions over concepts, such as income per capita and the dependency ratio, usable anywhere a concept is: filters, charts, transitions, timelines and domains. ADR 0001 planned user concepts in sqlite with the curated schema; phase 1 deferred coarse education groups to "a derived concept". Every concept value must be observed or missing with a reason.

## Decision

- **Four definition forms**, written in the rule language: a *formula* (arithmetic, `min`, `max`, `abs`, `round` over number and money concepts, plus `count`, `sum`, `mean`, `min`, `max` over a household's resident members); a *flag* (any predicate, giving states `yes` and `no`); a *recode* (category states grouped into new states, with an explicit `drop` list); *bins* (a number cut into states).
- **Inference.** Kind, unit, entity and waves are inferred from the inputs. The inferred unit is a suggestion the user may replace. Waves are those in which every input read at the concept's own wave is bound.
- **Missing values** pass on the input's reason for formulas, recodes and bins; division by zero and values outside every bin are `out_of_range`; dropped states are `unmapped`. A new reason, `incomplete`, covers a flag that is UNKNOWN and an aggregate with any missing member input.
- **Storage.** User concepts live in sqlite (`user_concept`), keyed `my.<name>`, with immutable keys, edited in place, and a store revision that every rule and cohort cache key includes. Curated derived concepts live in `concepts.toml` with a `definition` field and stated `kind` and `entity`, checked at startup. Two are seeded: `income_per_capita` and `dependency_ratio`.
- **Serving.** `get_concept` resolves curated, then user, then automatic keys. A derived concept's `ValuePlan` carries a `DerivedPlan` (definition plus input plans), and the DuckDB `relation` returns the usual columns, so every consumer works unchanged except where it named a source module.
- **Invalid and deleted concepts.** A user concept whose inputs vanish or change kind is listed as invalid; rules naming it fail validation, so dynamic cohorts become invalid through ADR 0009's fix panel. Deleting is refused while another user concept reads it.

## Why

- Four forms cover the stated examples and the deferred education groups without a general programming language. Flags make a rule reusable by name, which is what a "saved rule" would otherwise be.
- Member aggregates are needed for the dependency ratio, the plan's own example; restricting them to residents in `person_wave` for the same wave reuses the link rules already use, and leaves kinship and cross-wave households to phase 6.
- Passing on the input's reason keeps `not_collected` visible in coverage; `incomplete` is needed because an UNKNOWN or a partly missing household has no single input reason, and ADR 0001 forbids a missing value without one.
- `my.` keys can't collide with future curated or automatic keys, and read naturally in rules.
- Serving derived concepts through the plan and relation means no consumer needs a second code path. Measured cost is about one reading: 29–58 ms per wave for the two seed concepts.

## Consequences

- Editing a user concept changes every dynamic cohort that uses it at the next request; past cohort versions can't be reproduced. Concept versions can be added later, because cohorts store keys.
- `MissingReason` gains `incomplete`, which the UI labels and `missing(incomplete)` accepts.
- `ConceptValue.source` becomes optional; domain cards describe derived populations without a source module.
- User concepts are mutable, so they stay out of the versioned `/metadata` catalogue and are served with `no-store`.
