# 0012 The rule language: one custom grammar, with `f=` as its compact style

Date: 2026-11-13 · Status: accepted

## Context

Phase 5 adds a text syntax for predicates that must stay interchangeable with the chip builder, plus temporal rules and derived concepts (`docs/EXPLORER_PLAN.md`). Phase 4 already has a compact `f=` expression grammar for URLs (ADR 0008), with Python and TypeScript parsers tested on one fixture, and stores predicates as JSON documents. Temporal nodes have no `f=` form, yet URLs are the app's state and cohort API bodies carry `f=` texts. Derived concepts embed predicates and arithmetic, while `rules` already imports `concepts`.

## Decision

- **Custom syntax**, small and word-based, not a subset of SQL, CEL or Python.
- **One grammar, two writing styles.** The compact style is today's `f=` (symbols, `concept:expr@wave` atoms, no optional spaces); the readable style uses `and`, `or`, `not`, `x@2 in {a, b}`, `x >= 18`, quantifiers and line breaks. Styles may be mixed. Every valid `f=` value is a valid rule with the same tree; the compact formatter reproduces today's canonical `f=` text, and temporal nodes have a compact spelling (`exists waves a<b:…`), so URLs and `filters` in API bodies can carry any rule.
- **One parser per language** replaces the phase 4 expression parser; the condition atom keeps its scanner, ended also by whitespace. One shared fixture pins trees, both canonical texts, error messages and positions (code points).
- **Expressions only.** No `cohort x = …` statements and no comments. Name, kind and wave are cohort fields already, and the stored form is the document, so statement text and comments would be a second source of truth or silently lost.
- **Storage and names.** Rules are stored as JSON documents where they are used: dynamic cohort versions and derived concept definitions. A flag concept (`my.recently_divorced`) is the reusable named rule. `define` and call syntax are reserved for phase 6.
- **A `language` module** owns the syntax tree, the parser and formatters, documents, grounding, static checks against concept terms, definition inference and the reference evaluator. It is pure and imports only the standard library; `rules` and `concepts` both import its root. `rules` re-exports the node types it already exported.

## Why

- Existing languages bring semantics users would assume and we would have to forbid: SQL's two-valued reading of `NOT IN` with NULLs, CEL's list macros, arbitrary Python. None has wave references, quantifiers over waves or missing reasons, and none gives us parsers in both Python and TypeScript with identical error positions. Our grammar is a page of EBNF; each parser is about the size of today's `f=` codec.
- Making `f=` a style of the same grammar, rather than a second language, means one parser per runtime, and backward compatibility follows from the grammar: the old fixture still passes, except two invalid texts with spaces whose fragment moves.
- Derived concepts embed predicates (flags, `count(members where …)`), so `concepts` needs the tree and the evaluator. `rules` imports `concepts`, so the reverse import would be a cycle; a pure `language` module removes it and gives phase 6's relational nodes one home.

## Consequences

- `FilterSyntaxError` becomes a subclass of `RuleSyntaxError`; callers keep working.
- Readable formatting writes sugar (`in every wave`) in its explicit form; the editor keeps the user's text until save.
- Reserved words can't be concept keys; the concepts validator enforces it.
- Error messages are part of the fixture, so wording changes touch both parsers at once.
