# 0008 The active cohort and comparison live in the URL, not a cookie

Date: 2026-11-13 · Status: accepted · Amends ADR 0003 (cookie forwarding)

## Context

The active cohort is an `nids_cohort` cookie, set by `/saved-cohorts/activate` or a `cohort_id` parameter. ADR 0003 planned to forward it from Server Components, but the server-side fetch never did, so server-rendered pages ignored the active cohort. Phase 4 adds a second cohort for comparison, and ARCHITECTURE says "the URL is the state".

## Decision

- The active cohort is `cohort=<id>` and the comparison cohort is `vs=<id>`, both query parameters. Absent `cohort` means the entire dataset, and the sidebar says so.
- The `nids_cohort` cookie, `cohort_id`, `/saved-cohorts/activate` and `/session` are deleted. Old `cohort_id` bookmarks are not translated.
- `frontend/lib/scope.ts` owns both parameters. Every internal link builder carries them. Server Components pass them to the backend like any other query parameter.

## Why

- Server-side fetches need no cookie plumbing, which removes the recorded bug at its cause.
- Two cohorts in a cookie would make compare state invisible and unshareable. In the URL, a comparison is a link.
- Pages are dynamic and keyed by URL, so no cache can show one cohort's data under another's URL.

## Consequences

- Opening the app without parameters shows the entire dataset, even if a cohort was active last time. This is deliberate.
- A link built without `withScope` drops the scope. Mitigated by the single helper, a test over shell links, and the sidebar always naming the scope.
