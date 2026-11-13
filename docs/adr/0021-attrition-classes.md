# 0021 Attrition classes and the retained-versus-attrited comparison

Date: 2026-11-13 · Status: accepted

## Context

Phase 7 adds a view of who drops out of the panel and how they differed at baseline. `interview_outcome` has ten states. Not all of them mean "lost":

- Deaths are not attrition.
- Temporary sample members are followed only while they live with a continuing member, so "not tracked" and "not co-resident" are exits by design.
- Some people have a wave record but no outcome.

People also come back. For the wave-1 baseline, 5,309 people are non-respondents in wave 2 but only 4,388 in wave 3.

## Decision

- Each member of a cohort followed from baseline *b* is classified in every later wave as one of:
  - **no evidence** (no wave record);
  - **deceased** (the phase 3 death states);
  - **retained** (interviewed);
  - **attrited** (refused or not available, household non-response, not located, moved outside South Africa);
  - **not followed** (not tracked, not co-resident with a continuing member);
  - **unrecorded** (a record without an outcome).

  The rules apply in that order.
- Classes are per wave, never "ever lost".
- **Who drops out** compares retained against attrited at one chosen later wave, on concepts read at the baseline wave. It reports, per baseline state or bucket, both counts and the attrition rate (attrited / (retained + attrited)) beside the overall rate. The other classes are counted and shown, but they are in neither group.
- The classification and the use case live in `trajectories`. The comparison is `distributions`' phase 4 compare, reached through a port that `DistributionsFacade` satisfies. The ten outcome states are read raw, without the trajectory state space, so they are never folded into Other.
- Each class that a predicate can express carries its `f=` text, so the page links to the overview, where the group can be saved as a cohort. No-evidence and unrecorded people have no predicate and no link.

## Why

- Separating deaths and design exits from non-response matches how panel attrition is normally reported. It keeps the comparison about people who could have been interviewed.
- An attrition rate per baseline state answers "who drops out" directly. Comparing two distributions answers it only indirectly.
- Reusing compare keeps one axis rule (A ∪ B) and one implementation of the counting.

## Consequences

- The attrition view's numbers differ from a trajectory of `interview_outcome`: that trajectory folds states and counts everyone, while this view groups outcomes into six classes.
- Weighted attrition uses the baseline cross-sectional weight (ADR 0020); panel weights are refused, because they exist only for those who stayed.
