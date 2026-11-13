# 0023 Command palette: one search endpoint with sectioned, class-ranked results

Date: 2026-11-13 · Status: accepted · Replaces the shell lookup field

## Context

The shell's lookup field, focused by Ctrl/Cmd+K, finds person IDs, and household IDs in the viewed wave only. Concepts, variables, saved cohorts and views can't be searched (design audit F11), although they are half the content.

Person IDs are six digits (301011–799992). Household IDs are six digits, in disjoint ranges per wave (1xxxxx, 21xxxx–22xxxx, 30xxxx–31xxxx, 40xxxx–41xxxx). A number can be both a person ID and a wave-3 or wave-4 household ID.

## Decision

- A new `search` module serves `GET /search?q=&kinds=&limit=`. It returns groups of typed items (person, household, cohort, view, concept, variable), each with a `more` flag. The frontend builds the links, so they carry the scope.
- **Group order:** a digits-only query searches people and households only. An empty query returns recent cohorts and views. Any other text searches cohorts, views, curated concepts and variables. The frontend adds its static page entries.
- **Ranking within a group:** four match classes (exact, prefix, every word a word-prefix, substring), then a tie-break (complete four-wave concepts first), then shorter text. ID matches are by prefix, in ascending order.
- Automatic concepts appear once, as variables, linking to their automatic concept page.
- Household results carry their own wave, read from the record, so a household opens in its own wave whatever wave the page shows.
- The palette is a native modal `<dialog>` with the WAI-ARIA combobox and listbox pattern, grouped options, wrapping arrow keys, and focus restored on close. It replaces the lookup field. `/lookup` and `/lookup/suggestions` are deleted.
- Variable columns and curated concepts are loaded once per process and ranked in Python. IDs are queried by prefix. Cohorts and views are read per request.

## Why

- One endpoint gives one ranking rule, testable in the domain, instead of six client requests ranked separately.
- Sections, rather than one interleaved list, avoid comparing scores across unlike sources, and match the kinds users name.
- Disjoint household ID ranges make the wave unnecessary, which removes the lookup's main limitation.
- A separate module: the ranking belongs to no source module, and `survey` (planned) can later satisfy the ID and variable ports without changing the contract.

## Consequences

- The top-bar field becomes a button that opens the palette; muscle memory (Ctrl/Cmd+K) is kept.
- User concepts (sqlite) are not searchable until they exist; adding them means reloading the cached concept list on write.
