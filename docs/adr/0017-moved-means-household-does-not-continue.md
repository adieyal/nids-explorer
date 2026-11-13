# 0017 "Moved" means the household does not continue (mutual best resident overlap)

Date: 2026-11-13 · Status: accepted

## Context

The plan sketched `moved(a, b) = resident_overlap(household@a, household@b) < 0.5` and left open the threshold, head changes, roster-only cases and people with several household associations in one wave. NIDS has no dwelling identifier across waves, and household IDs are disjoint per wave, so a move has to be read from who lives with whom.

## Decision

- Household *h2* (wave *b*) **continues** *h1* (wave *a*) when each is the other's best match by shared residents (ties: lower hhid), computed on the direct pair of waves.
- A person **moved** between *a* and *b* when their resident household in *b* doesn't continue their household in *a*. No threshold.
- `household@w` is the person's **resident** household; a person is never resident in two households in one wave. Non-resident roster rows are not used.
- A **head change** is not a move. A person who isn't resident in either wave, or is deceased, has an UNKNOWN move.
- Non-adjacent pairs use the direct overlap, not a chain.

## Why

Measured on the 91,350 adjacent-wave pairs of people resident in both waves:

| definition | moves | flagged among 1,929 self-reported movers (wave 4 `a_moveyr`) | among 4,738 reported stayers |
|---|---|---|---|
| origin share < 0.5 | 8,701 | 976 | 417 |
| both shares < 0.5 | 1,989 | 271 | 108 |
| Jaccard < 0.5 | 13,971 | 1,253 | 840 |
| **not a mutual best match** | **8,605** | **966** | **400** |

- It agrees with the household continuity network, which draws the same continuation links, so the person and household views agree.
- It handles one-person households, which the origin-share rule never marks as moving.
- It has no threshold and is as precise as the origin-share rule (70.7% against 70.1%).
- Head changes occur in 35% of continuing households with one resident head in both waves (22,856 of 65,502); counting them would mark a third of stayers as movers.

## Consequences

- About half of self-reported movers moved with their whole household and are not detected; titles say "moved to another household", never "moved house". A dwelling-relocation event from the move-year questions is recorded as a finding.
- About 8% of reported stayers are flagged, typically when a larger group joined them.
- 13,678 adjacent pairs with a record in both waves but residency in at most one are UNKNOWN.
