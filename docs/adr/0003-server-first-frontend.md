# 0003 Server-first, modular Next.js frontend over a Flask JSON API

Date: 2026-11-13 · Status: accepted

## Context

The Next.js frontend is one catch-all route with client-side path matching; every component is a client component; styles sit in one 2,487-line `globals.css`. The Python backend serves both Flask HTML pages and JSON. A no-JavaScript fallback is no longer required.

## Decision

- Retire the Flask HTML interface; Flask remains as a JSON-only API. Keep hand-written Zod schemas with a contract check rather than moving to FastAPI and generated types; revisit if Python and TypeScript schemas drift.
- Use App Router file-based routes. Pages are Server Components fetching from Python on the server; client components only for interactive leaves.
- URL search parameters hold view state, parsed by typed per-feature codecs. Mutations are Server Actions.
- Group code by feature under `features/<feature>/` with a public `index.ts`, shared primitives under `ui/`, CSS Modules plus shared tokens. Enforce import boundaries with ESLint `no-restricted-imports`; enforce Python boundaries with `import-linter`.

## Consequences

- Phase 0 switches routing to files before feature work, so new work lands in the new structure.
- Legacy components and global styles migrate when a phase touches them; lint exemptions list what remains.
- Server-side fetching must forward the saved-cohort cookie to Python.
