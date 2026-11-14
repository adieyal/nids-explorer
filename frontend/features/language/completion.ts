// Autocomplete context for the rule editor (docs/design/phase5.md §9.1): what
// may be written at a cursor. The parser reads the text up to the word being
// typed and records what each step would accept where the text ends; the
// fixture's `completions` section pins the result.
import { CompletionStop, Parser, type Offers } from "./parser";
import { RuleSyntaxError } from "./spans";
import type { ExpectedOption, Expectation } from "./types";

const OPTION_ORDER: ExpectedOption["kind"][] = [
  "concept",
  "relative",
  "state",
  "reason",
  "wave",
  "variable",
  "keyword",
  "function",
];
const KEYWORD_ORDER = [
  "not",
  "exists",
  "every",
  "any",
  "and",
  "or",
  "in",
  "is",
  "missing",
  "wave",
  "waves",
  "first",
  "last",
  "household",
  "view",
  "previous",
];
const WORD = /^[A-Za-z0-9_]$/;
const WORD_START = /^[A-Za-z_]$/;

// The word at the cursor is replaced; the options are everything the grammar
// accepts there, except that functions and relatives are offered only for a
// typed prefix of their name. When the text before the word doesn't parse, the
// options are those recorded before the error. In a definition `previous` is
// also a wave (docs/design/phase6.md §2.6).
export function expectedAt(text: string, cursor: number, mode: "rule" | "definition" = "rule"): Expectation {
  const start = wordStart(text, cursor);
  const offers: Offers = { prefix: text.slice(start, cursor), options: [] };
  const parser = new Parser(text.slice(0, start), mode, offers);
  try {
    parser.expression();
  } catch (error) {
    if (!(error instanceof CompletionStop) && !(error instanceof RuleSyntaxError)) throw error;
  }
  return { replace: { start, end: cursor }, options: merged(offers.options) };
}

// Where the word ending at `cursor` starts: identifier characters, and one
// `.` joining a qualified concept key (`adult.a_marstt`).
function wordStart(text: string, cursor: number): number {
  let start = cursor;
  while (start > 0 && WORD.test(text[start - 1])) start -= 1;
  if (start > 0 && text[start - 1] === ".") {
    let qualifier = start - 1;
    while (qualifier > 0 && WORD.test(text[qualifier - 1])) qualifier -= 1;
    if (qualifier < start - 1 && WORD_START.test(text[qualifier])) start = qualifier;
  }
  return start;
}

// One option of each kind, in a fixed order; keywords, variables and
// functions joined without repeats.
function merged(options: ExpectedOption[]): ExpectedOption[] {
  const byKind = new Map<string, ExpectedOption>();
  for (const option of options) {
    const key = option.kind === "state" ? `state:${option.concept}` : option.kind;
    const known = byKind.get(key);
    if (known === undefined) byKind.set(key, option);
    else if (known.kind === "keyword" && option.kind === "keyword")
      byKind.set(key, { kind: "keyword", words: [...new Set([...known.words, ...option.words])] });
    else if (known.kind === "variable" && option.kind === "variable")
      byKind.set(key, { kind: "variable", names: [...new Set([...known.names, ...option.names])] });
    else if (known.kind === "function" && option.kind === "function")
      byKind.set(key, { kind: "function", names: [...new Set([...known.names, ...option.names])] });
  }
  return [...byKind.values()]
    .map((option) =>
      option.kind === "keyword"
        ? {
            kind: "keyword" as const,
            words: [...option.words].sort((a, b) => KEYWORD_ORDER.indexOf(a) - KEYWORD_ORDER.indexOf(b)),
          }
        : option,
    )
    .sort((a, b) => OPTION_ORDER.indexOf(a.kind) - OPTION_ORDER.indexOf(b.kind));
}
