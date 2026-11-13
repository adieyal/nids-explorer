# 0018 Life events and co-residence are curated concepts

Date: 2026-11-13 · Status: accepted

## Context

The plan asks for life events (birth, death, marriage, divorce or separation, household move, job gained or lost, school entry or exit) as a built-in, editable rule library, shown on a person timeline, as counts per cohort and as filters; and for `lives_with(relation)` as a rule function. Phase 5 made a flag concept the reusable named rule (ADR 0014) and reserved `define` (ADR 0012).

## Decision

- **Events are nine curated flag concepts** in `concepts.toml` (`event_birth`, `event_death`, `event_marriage`, `event_separation`, `event_moved_household`, `event_job_gained`, `event_job_lost`, `event_school_entry`, `event_school_exit`), written with `@previous` (ADR 0016), and a built-in `life_events` domain lists them. Built-ins are read-only; "Copy to my concepts" makes an editable `my.` concept.
- **Co-residence is three relation concepts**, `mother_coresidence`, `father_coresidence` and `partner_coresidence`: a curated concept may declare `relation` instead of bindings, with states `co_resident`, `in_other_household`, `absent`, `deceased` (and `no_partner`). They replace `lives_with`.
- **Surfaces:** an event strip on the person page from the timeline endpoint; an events table on the cohort page from a new `GET /distribution/states`; chips as for any concept.
- **No `events` module.** Event-specific code lives with its owners: the domain list in `domains`, state counts in `distributions`, two frontend components.
- A source may set `skip_null` so a question split across two columns of the same module (wave 4 enrolment by interview year) reads as one; the validator allows it only for a next source in the same module.

## Why

- Concepts already flow through every surface the plan asks for: the timeline, distributions, chips, trajectories and compare. A separate event catalogue would duplicate the concept store, its invalidation and its routes.
- As concepts, co-residence and events also work in charts and trajectories ("children's co-residence with their mother, wave 1 to 4"), which a predicate couldn't.
- Measured per wave (2 / 3 / 4): births 1,566 / 1,564 / 2,389; deaths 876 / 708 / 883; marriages 309 / 570 / 713; separations 238 / 262 / 307; household moves 2,199 / 2,823 / 3,583; jobs gained 1,134 / 1,942 / 2,674; jobs lost 1,686 / 1,182 / 1,469; school entries 164 / 308 / 276; school exits 1,169 / 1,131 / 1,641.

## Consequences

- Event definitions are visible and copyable; the choices behind them (cohabiting then "never married" counts as a separation, stopping work includes inactivity) are in the rule text.
- Wave 1 is not collected for events that compare with the previous wave; event surfaces show waves 2–4.
- A cold events table costs about 1–1.5 s; `distributions` caches per-wave people sets per concept revision.
- `define` stays reserved and unbuilt.
