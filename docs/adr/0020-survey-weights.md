# 0020 Survey weights: which weight applies to which view

Date: 2026-11-13 · Status: accepted

## Context

Every count in the explorer describes the downloaded sample. `DATA_REVIEW.md` says population estimates need an explicit choice of cross-sectional or longitudinal weight. The database holds two kinds:

- `household_wave.wgt`, a post-stratified household weight, in waves 1–4. It is set for households that completed the interview. Read for their resident members, it sums to the South African population of each year (≈ 49–55 million).
- `individual_derived.pweight`, a panel weight "w1 to wN", in waves 2–4 only. It is set for continuing sample members interviewed in that wave, calibrated to the wave-1 population and adjusted for attrition. It does not require an interview in every earlier wave.

Views differ in what they describe: one wave (charts), a cohort followed across waves with attrition and deaths shown as states (trajectories), or the people who left (attrition).

## Decision

- **Cross-sectional views** at wave *w* (charts, crosstabs, compare, the overview summary, the percentile card) use the household weight of the person's `person_wave.hhid` in *w*, only when the person is resident. Household-unit charts use the household weight directly.
- **Trajectories** use the baseline wave's cross-sectional weight, held for each person across all four waves. Attrition, deaths and gaps stay visible as states and are not corrected away.
- **Panel weights** apply only to trajectories followed from wave 1, using the end wave's `pweight`: `to` for the transition matrix, wave 4 otherwise. They are refused on single-wave views, on other baselines, and on the attrition view, each with a 400 `weights_unavailable` and a reason.
- **Never weighted:** person lists, members, exports, the dot diagram (its dots are sample people), concept coverage, data-quality counts and timeline cells.
- **Computation:** ports return `(n, weight sum)` tallies; the domain computes every statistic, with weights acting as frequencies. Integer counts give exactly today's results. Category folding, quintile edges and buckets stay unweighted, so turning weights on changes numbers, never the axis.
- **URL and labels:** `weights=cs|panel`, carried across pages like `cohort`. Responses carry a `weighting` block: the kind, the concept, the wave, and how many units carry the weight and how many don't. Counts become rounded estimates with the unweighted `n` beside them. The chip reads "Weighted (cross-sectional weight, wave 2)" or "Weighted (panel weight w1–w4)". The note says how many people are left out and why.
- The weights are two curated concepts (`household_weight`, `panel_weight`), so the label can link to their sources. `ConceptsFacade.weight_plan(kind, wave)` gives the column for a kind; each module decides which wave its view uses.
- No standard errors or confidence intervals; every weighted view says "point estimates only".

## Why

- **Cross-sectional weights for single-wave views** are what NIDS publishes for single-wave estimates. Restricting them to residents follows how the household weight is defined.
- **The baseline weight for trajectories** makes every cohort member carry one weight in every wave, so path counts, matrices and flows add up. Showing attrition as a state is the explorer's existing stance (phase 3), and an attrition-adjusted weight would contradict it within the same picture.
- **Panel weights need a baseline of wave 1 and an end wave.** They are only defined relative to the wave-1 population, and only for people interviewed in the end wave. Weighting dots or multi-wave paths with them would claim more correction than they make.
- **An unweighted axis** keeps compare, people lists and drill-down filters valid whether or not weights are on.
- **Refusing with a reason**, rather than switching weights silently, follows the project rule against masking fallbacks.

## Consequences

- Weighted figures exclude 9–28% of people with a record in a wave, mostly non-residents and members of non-responding households, and they say so in numbers.
- Every count field may now be an estimate. Schemas gain optional `n` fields and a `weighting` block.
- Design-based variance (clusters, strata) is a separate, later decision.
