# 0006 Trajectories send path counts, not per-person paths

Date: 2026-11-13 · Status: accepted

## Context

The legacy cohort page sends every cohort member's ID and four states to the browser (up to ~50,000 people). The browser then computes the dot layout, transition highlights and person tracing, and the server sends a paged employment table besides. Payloads must stay small and computation must sit on the server (`docs/ARCHITECTURE.md`: ports return aggregates and the domain computes statistics), and a parallel performance audit is tightening both.

## Decision

- The reader port returns **path counts**: the number of cohort members sharing each four-wave tuple of observations. The domain folds them into state paths and computes per-wave counts, the transition matrix for any wave pair, and adjacent-wave flows.
- `/trajectories` sends one view per request: path counts for the dot diagram (state indexes plus a count), the matrix, or the flows. Per-wave counts are always sent; nothing else is.
- People are listed by a separate paged endpoint for any selection (`at=<wave>:<state>`, repeatable), or a single `pid`. Each row carries the person's state path.
- The dot diagram is drawn from path groups. Hovering over a dot describes its path group, clicking it opens that group's people list, and tracing a person ID highlights the person's path group.

## Consequences

- The dot payload depends on the number of distinct paths (at most 11⁴ after folding, in practice a few hundred to a few thousand), not on cohort size.
- Tracing a person no longer marks one dot. It marks everyone who followed the same path, and says how many there are. That is more informative but different from today.
- The people endpoint rebuilds the trajectory so its state indexes match what the client saw. Survey data is immutable while the app runs, so a cache at the facade is safe if the performance audit asks for one.
