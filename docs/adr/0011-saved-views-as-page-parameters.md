# 0011 Saved views are stored page parameters, owned by a `views` module

Date: 2026-11-13 · Status: accepted

## Context

Phase 2 deferred saved views to phase 4: a named chart or table spec (concept, waves, chart type, split) that can be applied to any cohort. The overview already encodes its charts in the URL as repeated `c=` parameters (`<concept>` or `<concept>:by=<concept>`), and phase 3 will add transition views with their own parameters.

## Decision

- A saved view is `(name, page, params)`, where `params` is the ordered list of that page's view parameters: `c` and `wave` for the overview. Cohort, comparison and filter parameters are never part of a view.
- Applying a view writes its parameters into the URL, keeps `cohort`, `vs` and `f`, and adds `view=<id>` as a label. The page shows "modified" when the URL's view parameters differ from the view's.
- A new module, `views`, owns the records (sqlite table `saved_view`). It validates `c=` values with a Python mirror of the frontend codec, tested on a shared fixture (`tests/fixtures/chart_syntax_cases.json`).

## Why

- Storing the page's own URL parameters reuses each page's codec. There is no second representation of a chart spec to keep in sync, and when phase 3 adds a transitions page its views come for free.
- A view never names a cohort, so "apply to any cohort" holds by construction.
- A separate module rather than `distributions` or `cohorts`: views will span pages owned by different modules (overview charts in `distributions`, transitions in `trajectories`). One writer per record means one owner.

## Consequences

- "Chart type" is implied by the concept's kind and the split until the `c=` syntax grows an explicit type. Views inherit any such extension.
- A view naming a concept that later disappears is listed with issues and still applies. Its chart shows the same error a URL would.
