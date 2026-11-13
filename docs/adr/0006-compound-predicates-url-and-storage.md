# 0006 Compound predicates: URL grammar and storage document

Date: 2026-11-13 · Status: accepted

## Context

ADR 0004 fixed the predicate tree and its Kleene semantics. It left two encodings open: how OR, NOT and grouping appear in URLs, which today hold only ANDed `f=` conditions, and how a predicate is stored once cohorts keep predicates (phase 4). Phases 5 and 6 add wave variables, quantifiers and relational nodes to the same tree. Existing `f=` URLs and saved definitions must keep working.

## Decision

- **Nodes.** Add `Or(children)` and `Not(child)`. Grouping is nesting and has no node of its own.
- **URL grammar.** One `f=` value is an expression: `|` is or, `;` is and, `!` is not, `( )` groups. `!` binds tightest, then `;`, then `|`. Repeated `f=` values are still ANDed. The parser normalises: single-term groups collapse, and directly nested AND-in-AND and OR-in-OR are flattened. The formatter writes one `f=` value per top-level conjunct, and parenthesises a compound inside a compound of the other kind, so `(a;b)|c` is written, never `a;b|c`. Exact cases live in `tests/fixtures/filter_syntax_cases.json` (sections `compound` and `compound_invalid`), shared by the Python and TypeScript codecs.
- **Storage.** Predicates are stored as a JSON document in the fixture's shape (`{"kind": "or", "children": [...]}`, `{"kind": "in", "concept": …, "states": […], "at": "view"}`) with no version wrapper. The API carries canonical `f=` texts, not documents.

## Why

- `|`, `;`, `!`, `(` and `)` were invalid in every position where they now have meaning. So every old text parses to the same condition, and every old error keeps its fragment. Backward compatibility is a property of the grammar, not a translation layer.
- Symbols instead of words (`or`, `not`) keep the URL syntax compact and free of spaces. The phase 5 text syntax is where words belong.
- Parenthesising mixed compounds costs a few characters, and nobody has to remember precedence to read a URL.
- A JSON document instead of stored `f=` texts: phase 5 temporal nodes have no `f=` form. Storing documents now means new node kinds are additive, with no storage migration. A reader that meets an unknown kind reports the cohort as invalid instead of guessing.
- The chip builder edits only an OR of possibly negated conditions; any other shape is edited as text. That keeps the UI bounded while every predicate stays editable.

## Consequences

- Two codecs (`f=` text and JSON document) must agree. Both are tested on the same fixture predicates.
- This resolves the open item in ADR 0004's consequences ("OR, NOT and temporal rules need the text syntax or a JSON encoding").
- Browsers percent-encode the new symbols, as they already encode `:` and `,`. Readability refers to the decoded text.
