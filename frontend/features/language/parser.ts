// The rule parser: one grammar with a compact and a readable style
// (docs/adr/0012-rule-language-one-grammar.md, docs/design/phase5.md §1). It
// mirrors explorer/modules/language/domain/parser.py, which is the reference;
// both run tests/fixtures/rule_language_cases.json.
//
// A precedence-climbing parser over one expression grammar, reading tokens on
// demand because a compact condition atom is scanned by phase 4's rule rather
// than tokenised. Each step returns a node with its span and the spans of its
// descendants; combining steps checks kinds, resolves state tests and level 1
// conditions, desugars `in every wave`, `in any wave` and `in N consecutive
// waves`, and normalises: a one-term group is that term, and an AND directly
// in an AND (or an OR in an OR) is spliced.
import { CONCEPT, KEY, RELATIVES, RESERVED, STATE, WAVE, parseAtom, relativePrefix } from "./compact";
import { FilterSyntaxError, RuleSyntaxError, quoted } from "./spans";
import type {
  Aggregate,
  And,
  Bin,
  Definition,
  ExpectedOption,
  FunctionName,
  Group,
  HouseholdAt,
  HouseholdWave,
  InRange,
  Operator,
  Or,
  Order,
  Predicate,
  Reading,
  Relation,
  Relative,
  Span,
  Value,
  WaveOrder,
  WaveRef,
  WaveTerm,
} from "./types";

// Groups, negations, calls and quantifiers nested in one text.
const MAX_DEPTH = 16;
const MAX_LABEL = 80;
const WHITESPACE = " \t\n\r";
const STOPS = "|;()";
const SYMBOLS = [
  "!=", "<=", ">=", "->", "..", "|", ";", "!", "(", ")", "=", "<", ">", "+",
  "-", "*", "/", "{", "}", ",", ":", "@",
];
// Tokens after which a condition, not a value, is expected.
const LOGICAL = new Set(["and", "or", "not", "|", ";", "!", ":", "where"]);
const OPERATORS = new Set([
  "|", ";", ")", ",", ":", "=", "!=", "<", "<=", ">", ">=", "+", "*", "/", "..",
  "}", "and", "or", "in", "is",
]);
const RELATIONS = new Set<string>(["=", "!=", "<", "<=", ">", ">="]);
export const FUNCTIONS: readonly FunctionName[] = ["min", "max", "abs", "round"];
const AGGREGATES = new Set<string>(["count", "sum", "mean", "min", "max"]);
const PREDICATE_KINDS = new Set<string>([
  "and", "or", "not", "in", "range", "missing", "compare", "moved", "exists", "every",
]);
// Offered, like FUNCTIONS, only for a typed prefix of their name.
const HOUSEHOLD_FUNCTIONS = ["moved", "resident_overlap"];
const DIGIT = /^[0-9]$/;
const WORD_START = /^[A-Za-z_]$/;
const WORD = /^[A-Za-z0-9_]$/;
const ALNUM = /^[\p{L}\p{N}_]$/u;

// Paths are child indices joined with "." ("" for the root): And/Or children
// `i`; Not child `0`; quantifier body `0`; Compare left `0`, right `1`;
// Arithmetic left `0`, right `1`; Call arguments `i`; a members aggregate's
// `where` or `of` `0`. In a definition, a recode group or a bin `i`.
export type Spans = Map<string, Span>;

export type ParsedRule = { predicate: Predicate; spans: Spans };
export type ParsedDefinition = { definition: Definition; spans: Spans };

// Parses a rule in either style, or both mixed; throws RuleSyntaxError.
export function parseRule(text: string): ParsedRule {
  const parser = new Parser(text, "rule");
  const node = parser.expression();
  parser.expectEnd();
  return { predicate: parser.predicate(node), spans: node.spans };
}

// Parses a derived concept definition: a recode, bins, or an expression (a
// predicate is a flag, a value a formula); throws RuleSyntaxError.
export function parseDefinition(text: string): ParsedDefinition {
  const parser = new Parser(text, "definition");
  const [definition, spans] = parser.definition();
  parser.expectEnd();
  return { definition, spans };
}

// Parses URL filters, each one rule, into one AND whose children are never
// ANDs; `null` when there are no filters. Throws FilterSyntaxError, which also
// refuses a wave variable no quantifier binds.
export function parseFilters(texts: readonly string[]): And | null {
  const children = spliced("and", texts.map(parseExpression));
  return children.length ? { kind: "and", children } : null;
}

// Parses one `f=` value; throws FilterSyntaxError.
export function parseExpression(text: string): Predicate {
  let parsed: ParsedRule;
  try {
    parsed = parseRule(text);
  } catch (error) {
    if (!(error instanceof RuleSyntaxError)) throw error;
    throw new FilterSyntaxError(error.text, error.start, error.end, error.reason);
  }
  const free = freeVariable(parsed.predicate, "", new Set(), parsed.spans, text);
  if (free !== null) {
    const [name, span] = free;
    throw new FilterSyntaxError(
      text,
      span.start,
      span.end,
      `wave variable ${quoted(name)} is not bound by exists or every`,
    );
  }
  return parsed.predicate;
}

// A token of rule text for highlighting; `ident` is split into reserved words
// and other names.
export type Highlight = {
  kind: "keyword" | "name" | "number" | "string" | "symbol" | "atom" | "bad";
  start: number;
  end: number;
};

// The tokens of `text` as the scanner reads them, for the editor's
// highlighting. A run holding `:` with text after it is one compact condition
// atom. Never throws: what the scanner rejects (an unclosed string) is `bad`.
export function tokenize(text: string): Highlight[] {
  const parser = new Parser(text, "rule"),
    tokens: Highlight[] = [];
  for (let start = parser.skip(); start < text.length; start = parser.skip()) {
    let token: Token;
    const atom = parser.atomAt(start),
      colon = atom ? start + atom.text.indexOf(":") : -1;
    if (atom && colon + 1 < atom.end) token = atom;
    else
      try {
        token = parser.tokenAt(start, false);
      } catch (error) {
        if (!(error instanceof RuleSyntaxError)) throw error;
        token = { kind: "bad", text: "", start, end: Math.max(error.end, start + 1) };
      }
    const kind =
      token.kind === "ident" ? (RESERVED.has(token.text) ? "keyword" : "name") : token.kind;
    if (kind !== "end") tokens.push({ kind, start: token.start, end: token.end });
    parser.position = Math.max(token.end, start + 1);
  }
  return tokens;
}

type Token = {
  kind: "ident" | "number" | "string" | "symbol" | "atom" | "end" | "bad";
  text: string;
  start: number;
  end: number;
};

// A parsed predicate or value with its span, the spans of its descendants by
// path (the root "" included), and the bare text of an unparenthesised
// identifier or number with no wave, which may be a state key.
type Node = {
  item: Predicate | Value;
  span: Span;
  spans: Spans;
  bare: string | null;
};

function node(item: Predicate | Value, span: Span, spans: Spans, bare: string | null = null): Node {
  return { item, span, spans, bare };
}

// `of` is written only for a relative, so documents without it keep their shape.
function relative(of: Relative | null | undefined): { of?: Relative } {
  return of === null || of === undefined ? {} : { of };
}

// What completion collects while the parser reads text cut at the cursor;
// `prefix` is the word being typed there.
export type Offers = { prefix: string; options: ExpectedOption[] };

// Ends a parse once completion knows what the cursor expects.
export class CompletionStop extends Error {}

function isPredicate(item: Predicate | Value): item is Predicate {
  return PREDICATE_KINDS.has(item.kind);
}

// `position` is the next unread character; `last` is the last token read,
// which error messages refer to. With `offers`, the text ends at a cursor and
// each step that reaches the end records what it would accept there.
export class Parser {
  position = 0;
  last: Token | null = null;
  depth = 0;
  scope: string[][] = [];

  constructor(
    readonly text: string,
    readonly mode: "rule" | "definition",
    readonly offers: Offers | null = null,
  ) {}

  // Scanning

  skip(): number {
    while (this.position < this.text.length && WHITESPACE.includes(this.text[this.position]))
      this.position += 1;
    return this.position;
  }

  tokenAt(start: number, signed: boolean): Token {
    const text = this.text;
    if (start >= text.length) return { kind: "end", text: "", start, end: start };
    const character = text[start];
    if (character === '"') return this.string(start);
    if (DIGIT.test(character) || (signed && character === "-" && digit(text, start + 1))) {
      let end = start + 1;
      while (end < text.length && DIGIT.test(text[end])) end += 1;
      if (end + 1 < text.length && text[end] === "." && digit(text, end + 1)) {
        end += 2;
        while (end < text.length && DIGIT.test(text[end])) end += 1;
      }
      return { kind: "number", text: text.slice(start, end), start, end };
    }
    if (WORD_START.test(character)) {
      let end = wordEnd(text, start);
      while (end + 1 < text.length && text[end] === "." && WORD_START.test(text[end + 1]))
        end = wordEnd(text, end + 1);
      return { kind: "ident", text: text.slice(start, end), start, end };
    }
    for (const symbol of SYMBOLS)
      if (text.startsWith(symbol, start))
        return { kind: "symbol", text: symbol, start, end: start + symbol.length };
    let end = start + 1;
    while (end < text.length && !WHITESPACE.includes(text[end]) && !STOPS.includes(text[end]))
      end += 1;
    return { kind: "bad", text: text.slice(start, end), start, end };
  }

  string(start: number): Token {
    const text = this.text;
    let end = start + 1;
    let content = "";
    while (end < text.length && text[end] !== '"') {
      if (text[end] === "\n") throw this.error(start, end, "a string can't hold a line break");
      if (text[end] === "\\" && end + 1 < text.length && '"\\'.includes(text[end + 1])) end += 1;
      content += text[end];
      end += 1;
    }
    if (end >= text.length)
      throw this.error(start, text.length, `'${text.slice(start)}' has no closing '"'`);
    if ([...content].length > MAX_LABEL)
      throw this.error(start, end + 1, `a label has at most ${MAX_LABEL} characters`);
    return { kind: "string", text: content, start, end: end + 1 };
  }

  peek(signed = false): Token {
    return this.tokenAt(this.skip(), signed);
  }

  peekSecond(): Token {
    const first = this.peek();
    let position = first.end;
    while (position < this.text.length && WHITESPACE.includes(this.text[position])) position += 1;
    return this.tokenAt(position, false);
  }

  take(signed = false): Token {
    const token = this.peek(signed);
    this.position = token.end;
    this.last = token;
    return token;
  }

  // The text from `start` to the next whitespace, `|`, `;`, `(` or `)`, or
  // that one character.
  runAt(start: number): string {
    let end = start;
    while (end < this.text.length && !WHITESPACE.includes(this.text[end]) && !STOPS.includes(this.text[end]))
      end += 1;
    return this.text.slice(start, Math.max(end, start + 1));
  }

  // A compact condition atom starting at `start`: a run holding `:` that isn't
  // a negation. The run ends at the first whitespace, `|`, `;`, `(` or `)`; a
  // `(` right after `:missing` opens the reason list, which is consumed
  // through the next `)` (phase 4's rule).
  atomAt(start: number): Token | null {
    const text = this.text;
    if (start >= text.length || '!-"{'.includes(text[start])) return null;
    let end = start;
    for (;;) {
      while (end < text.length && !WHITESPACE.includes(text[end]) && !STOPS.includes(text[end])) end += 1;
      if (end < text.length && text[end] === "(" && text.slice(start, end).endsWith(":missing")) {
        const closing = text.indexOf(")", end);
        end = closing < 0 ? text.length : closing + 1;
        continue;
      }
      break;
    }
    if (!text.slice(start, end).includes(":")) return null;
    return { kind: "atom", text: text.slice(start, end), start, end };
  }

  error(start: number, end: number, message: string): RuleSyntaxError {
    return new RuleSyntaxError(this.text, start, end, message);
  }

  deeper(token: Token): void {
    if (this.depth === MAX_DEPTH)
      throw this.error(
        token.start,
        token.end,
        `groups, negations, calls and quantifiers nest at most ${MAX_DEPTH} deep`,
      );
    this.depth += 1;
  }

  endWord(): string {
    return this.mode === "definition" ? "the end of the definition" : "the end of the rule";
  }

  expectEnd(): void {
    const token = this.peek();
    if (token.kind === "end") return;
    if (token.text === ")") throw this.error(token.start, token.end, "')' has no matching '('");
    throw this.unexpectedAfterTerm(token, this.endWord());
  }

  unexpectedAfterTerm(token: Token, alternative: string): RuleSyntaxError {
    if (token.text === "(") return this.error(token.start, token.end, "'(' follows a complete condition");
    const run = this.runAt(token.start);
    return this.error(
      token.start,
      token.start + run.length,
      `expected 'and', 'or' or ${alternative}, found ${quoted(run)}`,
    );
  }

  // Completion

  // Records what the cursor accepts when `token` is the end of the text.
  offer(token: Token, ...options: ExpectedOption[]): boolean {
    if (this.offers === null || token.kind !== "end") return false;
    this.offers.options.push(...options);
    return true;
  }

  // Records options and ends the parse when `token` is the end of the text.
  offerOnly(token: Token, ...options: ExpectedOption[]): void {
    if (this.offer(token, ...options)) throw new CompletionStop();
  }

  bound(): string[] {
    return [...new Set(this.scope.flat())];
  }

  waveOptions(): ExpectedOption[] {
    const names = this.bound();
    return [
      { kind: "wave" },
      ...(names.length ? [{ kind: "variable" as const, names }] : []),
      { kind: "keyword", words: ["first", "last", ...this.previous()] },
    ];
  }

  // The waves of `moved` and `household@`: no observed waves.
  householdWaveOptions(): ExpectedOption[] {
    const names = this.bound();
    return [
      { kind: "wave" },
      ...(names.length ? [{ kind: "variable" as const, names }] : []),
      { kind: "keyword", words: ["view", ...this.previous()] },
    ];
  }

  // `previous` is offered in definitions only (docs/design/phase6.md §2.6).
  previous(): string[] {
    return this.mode === "definition" ? ["previous"] : [];
  }

  // Kinds

  predicate(node: Node): Predicate {
    if (isPredicate(node.item)) return node.item;
    const found =
      node.item.kind === "number" ? "a number" : node.item.kind === "reading" ? "a reading" : "a value";
    throw this.error(node.span.start, node.span.end, `expected a condition, found ${found}`);
  }

  value(node: Node): Value {
    if (isPredicate(node.item))
      throw this.error(node.span.start, node.span.end, "expected a value, found a condition");
    return node.item;
  }

  // Expressions

  expression(): Node {
    const token = this.peek();
    this.offer(token, { kind: "keyword", words: ["exists", "every"] });
    if (token.kind === "ident" && (token.text === "exists" || token.text === "every"))
      return this.quantified();
    return this.disjunction();
  }

  disjunction(): Node {
    const nodes = [this.conjunction()];
    for (;;) {
      const token = this.peek();
      if (isPredicate(nodes[nodes.length - 1].item)) this.offer(token, { kind: "keyword", words: ["or"] });
      if (!((token.text === "|" || token.text === "or") && (token.kind === "symbol" || token.kind === "ident")))
        break;
      this.take();
      nodes.push(this.conjunction());
    }
    return nodes.length === 1 ? nodes[0] : this.compound("or", nodes);
  }

  conjunction(): Node {
    const nodes = [this.negation()];
    for (;;) {
      const token = this.peek();
      if (isPredicate(nodes[nodes.length - 1].item)) this.offer(token, { kind: "keyword", words: ["and"] });
      if (!((token.text === ";" || token.text === "and") && (token.kind === "symbol" || token.kind === "ident")))
        break;
      this.take();
      nodes.push(this.negation());
    }
    return nodes.length === 1 ? nodes[0] : this.compound("and", nodes);
  }

  compound(kind: "and" | "or", nodes: Node[]): Node {
    const children: Predicate[] = [];
    const spans: Spans = new Map();
    for (const child of nodes) {
      const item = this.predicate(child);
      if (item.kind === kind) {
        for (const [path, span] of child.spans) {
          if (!path) continue;
          const [head, ...rest] = path.split(".");
          spans.set([children.length + Number(head), ...rest].join("."), span);
        }
        children.push(...item.children);
      } else {
        under(children.length, child.spans, spans);
        children.push(item);
      }
    }
    const span = { start: nodes[0].span.start, end: nodes[nodes.length - 1].span.end };
    spans.set("", span);
    return node({ kind, children }, span, spans);
  }

  negation(): Node {
    const token = this.peek();
    this.offer(token, { kind: "keyword", words: ["not"] });
    if (token.kind === "ident" && (token.text === "exists" || token.text === "every")) {
      const quantifier = this.quantified();
      throw this.error(
        quantifier.span.start,
        quantifier.span.end,
        `put the ${token.text} … in parentheses to combine it`,
      );
    }
    if ((token.kind === "symbol" && token.text === "!") || (token.kind === "ident" && token.text === "not")) {
      this.deeper(token);
      this.take();
      const child = this.negation();
      this.depth -= 1;
      const span = { start: token.start, end: child.span.end };
      return node({ kind: "not", child: this.predicate(child) }, span, under(0, child.spans, new Map([["", span]])));
    }
    return this.postfixed();
  }

  postfixed(): Node {
    const operand = this.comparison();
    const token = this.peek();
    if (isPredicate(operand.item)) this.offer(token, { kind: "keyword", words: ["in"] });
    if (token.kind === "ident" && token.text === "in" && !this.sugarFollows())
      this.offerOnly(this.peekSecond(), { kind: "keyword", words: ["every", "any"] });
    if (!(token.kind === "ident" && token.text === "in" && this.sugarFollows())) return operand;
    this.take();
    const word = this.take();
    if (word.text === "every" || word.text === "any") {
      const end = this.expectWord("wave", word);
      const body = this.predicate(operand);
      const name = fresh(body, this.bound(), 1)[0];
      const replaced = replaceView(body, name);
      const span = { start: operand.span.start, end };
      const quantifier: Predicate = {
        kind: word.text === "every" ? "every" : "exists",
        variables: [name],
        constraints: [],
        body: replaced,
      };
      return node(quantifier, span, under(0, operand.spans, new Map([["", span]])));
    }
    const count = Number(word.text);
    if (!(count >= 2 && count <= 4)) throw this.error(word.start, word.end, "consecutive waves count from 2 to 4");
    const consecutive = this.take();
    const end = this.expectWord("waves", consecutive);
    const body = this.predicate(operand);
    const names = fresh(body, this.bound(), count);
    const span = { start: operand.span.start, end };
    const children: Predicate[] = [];
    const spans: Spans = new Map([["", span], ["0", span]]);
    for (const name of names) {
      const replaced = replaceView(body, name);
      if (replaced.kind === "and") {
        for (const [path, childSpan] of operand.spans) {
          if (!path) continue;
          const [head, ...rest] = path.split(".");
          spans.set(["0", children.length + Number(head), ...rest].join("."), childSpan);
        }
        children.push(...replaced.children);
      } else {
        for (const [path, childSpan] of under(children.length, operand.spans, new Map()))
          spans.set(`0.${path}`, childSpan);
        children.push(replaced);
      }
    }
    const constraints: WaveOrder[] = names
      .slice(1)
      .map((name, index) => ({ left: { var: names[index] }, order: "->", right: { var: name } }));
    return node(
      { kind: "exists", variables: names, constraints, body: { kind: "and", children } },
      span,
      spans,
    );
  }

  // After `in`: `every`, `any` or an integer followed by `consecutive`.
  sugarFollows(): boolean {
    const afterIn = this.peekSecond();
    if (afterIn.kind === "ident" && (afterIn.text === "every" || afterIn.text === "any")) return true;
    if (afterIn.kind !== "number" || !WAVE.test(afterIn.text)) return false;
    let position = afterIn.end;
    while (position < this.text.length && WHITESPACE.includes(this.text[position])) position += 1;
    const following = this.tokenAt(position, false);
    return following.kind === "ident" && following.text === "consecutive";
  }

  expectWord(word: string, after: Token): number {
    const token = this.peek();
    if (token.kind !== "ident" || token.text !== word) {
      if (token.kind === "end")
        throw this.error(after.start, after.end, `${quoted(word)} is missing after ${quoted(after.text)}`);
      throw this.error(token.start, token.end, `expected ${quoted(word)}, found ${quoted(token.text)}`);
    }
    this.take();
    return token.end;
  }

  comparison(): Node {
    const left = this.sum();
    const token = this.peek();
    if (left.item.kind === "reading") this.offer(token, { kind: "keyword", words: ["in", "is", "not"] });
    if (token.kind === "symbol" && RELATIONS.has(token.text)) {
      this.take();
      if (left.item.kind === "reading" && (token.text === "=" || token.text === "!="))
        this.offerOnly(this.peek(true), { kind: "state", concept: left.item.concept });
      const right = this.sum();
      return this.test(left, token, right);
    }
    if (token.kind === "ident" && token.text === "in" && !this.sugarFollows()) {
      this.take();
      return this.membership(left, token, false);
    }
    if (token.kind === "ident" && token.text === "not") {
      const following = this.peekSecond();
      this.offerOnly(following, { kind: "keyword", words: ["in"] });
      if (following.kind === "ident" && following.text === "in") {
        this.take();
        const inToken = this.take();
        return this.membership(left, inToken, true);
      }
    }
    if (token.kind === "ident" && token.text === "is") {
      this.take();
      return this.missing(left, token);
    }
    return left;
  }

  reading(node: Node, operator: Token): Reading {
    if (node.item.kind === "reading") return node.item;
    this.value(node);
    throw this.error(node.span.start, node.span.end, `${quoted(operator.text)} tests a reading, found a value`);
  }

  test(left: Node, operator: Token, right: Node): Node {
    const relation = operator.text as Relation;
    const span = { start: left.span.start, end: right.span.end };
    const root = (): Spans => new Map([["", span]]);
    const negated = (): Spans => new Map([["", span], ["0", span]]);
    if ((relation === "=" || relation === "!=") && right.bare !== null) {
      const state = right.bare;
      if (right.item.kind === "reading" && !STATE.test(state))
        throw this.error(right.span.start, right.span.end, `write a wave on a reading on the right: ${state}@view`);
      if (right.item.kind === "reading" && left.item.kind !== "reading")
        throw this.error(right.span.start, right.span.end, `${quoted(state)} is a state; only a reading can equal it`);
      if (left.item.kind === "reading" && STATE.test(state)) {
        const { concept, at, of } = left.item;
        const condition: Predicate = { kind: "in", concept, states: [state], at, ...relative(of) };
        if (relation === "=") return node(condition, span, root());
        return node({ kind: "not", child: condition }, span, negated());
      }
    }
    const leftValue = this.value(left);
    const rightValue = this.value(right);
    if (leftValue.kind === "reading" && rightValue.kind === "number" && right.bare !== null) {
      const { concept, at, of } = leftValue;
      const number = rightValue.value;
      const inRange = (minimum: number | null, maximum: number | null, upperInclusive: boolean): InRange => ({
        kind: "range",
        concept,
        minimum,
        maximum,
        upperInclusive,
        at,
        ...relative(of),
      });
      switch (relation) {
        case ">=":
          return node(inRange(number, null, true), span, root());
        case "<=":
          return node(inRange(null, number, true), span, root());
        case "<":
          return node(inRange(null, number, false), span, root());
        case ">":
          return node({ kind: "not", child: inRange(null, number, true) }, span, negated());
      }
    }
    const spans = root();
    under(0, left.spans, spans);
    under(1, right.spans, spans);
    return node({ kind: "compare", left: leftValue, relation, right: rightValue }, span, spans);
  }

  membership(left: Node, operator: Token, negated: boolean): Node {
    const { concept, at, of } = this.reading(left, operator);
    const token = this.peek(true);
    let condition: Predicate;
    let end: number;
    if (token.kind === "symbol" && token.text === "{") {
      let states: string[];
      [states, end] = this.states(concept);
      condition = { kind: "in", concept, states, at, ...relative(of) };
    } else {
      let minimum, maximum, upperInclusive;
      [minimum, maximum, upperInclusive, end] = this.range(operator, "a set {…} or a range a..b");
      condition = { kind: "range", concept, minimum, maximum, upperInclusive, at, ...relative(of) };
    }
    const span = { start: left.span.start, end };
    if (negated) return node({ kind: "not", child: condition }, span, new Map([["", span], ["0", span]]));
    return node(condition, span, new Map([["", span]]));
  }

  states(concept: string): [string[], number] {
    const opening = this.take();
    const states: string[] = [];
    let after = opening;
    for (;;) {
      const token = this.peek(true);
      this.offerOnly(token, { kind: "state", concept });
      if (token.kind === "end")
        throw this.error(opening.start, this.text.length, `${quoted(this.text.slice(opening.start))} has no closing '}'`);
      if (token.text === "}" && token.kind === "symbol") {
        if (!states.length) throw this.error(opening.start, token.end, "the set is empty");
        throw this.error(after.start, after.end, "a state is missing after ','");
      }
      if (token.text === "," && token.kind === "symbol")
        throw this.error(after.start, after.end, `a state is missing after ${quoted(after.text)}`);
      this.take(true);
      if ((token.kind !== "ident" && token.kind !== "number") || !STATE.test(token.text))
        throw this.error(token.start, token.end, `${quoted(token.text)} is not a state key`);
      if (RESERVED.has(token.text))
        throw this.error(token.start, token.end, `${quoted(token.text)} is a reserved word, not a state key`);
      states.push(token.text);
      const separator = this.peek();
      if (separator.kind === "symbol" && separator.text === "}") {
        this.take();
        return [states, separator.end];
      }
      if (separator.kind === "symbol" && separator.text === ",") {
        after = this.take();
        continue;
      }
      if (separator.kind === "end")
        throw this.error(opening.start, this.text.length, `${quoted(this.text.slice(opening.start))} has no closing '}'`);
      throw this.error(separator.start, separator.end, `expected ',' or '}', found ${quoted(separator.text)}`);
    }
  }

  // `[NUMBER] '..' ['<'] [NUMBER]`, with at least one bound.
  range(after: Token, expected: string): [number | null, number | null, boolean, number] {
    const token = this.peek(true);
    let minimum: number | null = null;
    const start = token.start;
    const where = after.text === "in" ? ` after ${quoted(after.text)}` : "";
    if (token.kind === "number") {
      this.take(true);
      minimum = Number(token.text);
      const dots = this.peek();
      if (dots.kind !== "symbol" || dots.text !== "..")
        throw this.error(token.start, token.end, `expected ${expected}${where}, found ${quoted(token.text)}`);
    } else if (token.kind !== "symbol" || token.text !== "..") {
      if (token.kind === "end")
        throw this.error(after.start, after.end, `${expected} is missing after ${quoted(after.text)}`);
      throw this.error(token.start, token.end, `expected ${expected}${where}, found ${quoted(token.text)}`);
    }
    const dots = this.take();
    let end = dots.end;
    let upperInclusive = true;
    const less = this.peek();
    if (less.kind === "symbol" && less.text === "<" && less.start === end) {
      this.take();
      upperInclusive = false;
      end = less.end;
    }
    const bound = this.peek(true);
    let maximum: number | null = null;
    if (bound.kind === "number" && bound.start === end) {
      this.take(true);
      maximum = Number(bound.text);
      end = bound.end;
    } else if (!upperInclusive) {
      throw this.error(dots.start, end, "a range needs an upper bound after '<'");
    }
    if (minimum === null && maximum === null) throw this.error(start, end, "a range needs at least one bound");
    return [minimum, maximum, upperInclusive, end];
  }

  missing(left: Node, operator: Token): Node {
    const { concept, at, of } = this.reading(left, operator);
    let negated = false;
    let token = this.peek();
    this.offerOnly(token, { kind: "keyword", words: ["not", "missing"] });
    if (token.kind === "ident" && token.text === "not") {
      this.take();
      negated = true;
      token = this.peek();
      this.offerOnly(token, { kind: "keyword", words: ["missing"] });
    }
    if (token.kind !== "ident" || token.text !== "missing") {
      if (token.kind === "end") throw this.error(operator.start, operator.end, "'missing' is missing after 'is'");
      throw this.error(token.start, token.end, `expected 'missing' after 'is', found ${quoted(token.text)}`);
    }
    this.take();
    let end = token.end;
    let reasons: string[] = [];
    const opening = this.peek();
    if (opening.kind === "symbol" && opening.text === "(") [reasons, end] = this.reasons();
    const span = { start: left.span.start, end };
    const condition: Predicate = { kind: "missing", concept, reasons, at, ...relative(of) };
    if (negated) return node({ kind: "not", child: condition }, span, new Map([["", span], ["0", span]]));
    return node(condition, span, new Map([["", span]]));
  }

  reasons(): [string[], number] {
    const opening = this.take();
    const reasons: string[] = [];
    for (;;) {
      const token = this.peek();
      this.offerOnly(token, { kind: "reason" });
      if (token.kind === "end")
        throw this.error(opening.start, this.text.length, `${quoted(this.text.slice(opening.start))} has no closing ')'`);
      if (token.kind === "symbol" && token.text === ")" && !reasons.length)
        throw this.error(opening.start, token.end, "the reason list is empty");
      this.take();
      if (token.kind !== "ident" || !KEY.test(token.text))
        throw this.error(token.start, token.end, `${quoted(token.text)} is not a missing reason key`);
      reasons.push(token.text);
      const separator = this.peek();
      if (separator.kind === "symbol" && separator.text === ")") {
        this.take();
        return [reasons, separator.end];
      }
      if (separator.kind === "symbol" && separator.text === ",") {
        this.take();
        continue;
      }
      if (separator.kind === "end")
        throw this.error(opening.start, this.text.length, `${quoted(this.text.slice(opening.start))} has no closing ')'`);
      throw this.error(separator.start, separator.end, `expected ',' or ')', found ${quoted(separator.text)}`);
    }
  }

  // Values

  sum(): Node {
    let operand = this.term();
    for (;;) {
      const token = this.peek();
      if (!(token.kind === "symbol" && (token.text === "+" || token.text === "-"))) return operand;
      this.take();
      operand = this.arithmetic(operand, token, this.term());
    }
  }

  term(): Node {
    let operand = this.factor();
    for (;;) {
      const token = this.peek();
      if (!(token.kind === "symbol" && (token.text === "*" || token.text === "/"))) return operand;
      this.take();
      operand = this.arithmetic(operand, token, this.factor());
    }
  }

  arithmetic(left: Node, operator: Token, right: Node): Node {
    const span = { start: left.span.start, end: right.span.end };
    const item: Value = {
      kind: "arithmetic",
      operator: operator.text as Operator,
      left: this.value(left),
      right: this.value(right),
    };
    const spans: Spans = new Map([["", span]]);
    under(0, left.spans, spans);
    under(1, right.spans, spans);
    return node(item, span, spans);
  }

  factor(): Node {
    const start = this.skip();
    const atom = this.atomAt(start);
    if (atom !== null) return this.atom(atom);
    const token = this.peek(true);
    if (this.offers !== null && token.kind === "end") {
      const prefix = this.offers.prefix;
      const names = prefix ? [...FUNCTIONS, ...HOUSEHOLD_FUNCTIONS].filter((name) => name.startsWith(prefix)) : [];
      const relatives = prefix && RELATIVES.some((name) => name.startsWith(prefix));
      this.offerOnly(
        token,
        { kind: "concept" },
        ...(relatives ? [{ kind: "relative" as const }] : []),
        ...(names.length ? [{ kind: "function" as const, names }] : []),
      );
    }
    if (token.kind === "number") {
      this.take(true);
      const span = { start: token.start, end: token.end };
      return node({ kind: "number", value: Number(token.text) }, span, new Map([["", span]]), token.text);
    }
    if (token.kind === "ident" && !RESERVED.has(token.text)) {
      if (token.end < this.text.length && this.text[token.end] === "(")
        throw this.error(token.start, token.end, `unknown function ${quoted(token.text)}`);
      return this.readingNode();
    }
    if (
      token.kind === "ident" &&
      ((FUNCTIONS as readonly string[]).includes(token.text) || AGGREGATES.has(token.text)) &&
      token.end < this.text.length &&
      this.text[token.end] === "("
    )
      return this.call();
    if (
      token.kind === "ident" &&
      HOUSEHOLD_FUNCTIONS.includes(token.text) &&
      token.end < this.text.length &&
      this.text[token.end] === "("
    )
      return token.text === "moved" ? this.moved() : this.overlap();
    if (token.kind === "symbol" && token.text === "(") return this.group();
    if (token.kind === "symbol" && token.text === "-") {
      const following = this.tokenAt(token.end, false);
      throw this.error(token.start, Math.max(following.end, token.end), "negate a number only; write 0 - x");
    }
    if (token.kind === "string") throw this.error(token.start, token.end, "a string is only allowed as a label");
    throw this.missingOperand(token);
  }

  missingOperand(token: Token): RuleSyntaxError {
    const last = this.last;
    const isOperator = token.kind === "end" || OPERATORS.has(token.text);
    if (last === null) {
      if (token.kind === "end") return this.error(token.start, token.end, "the rule is empty");
      if (token.text === ")") return this.error(token.start, token.end, "')' has no matching '('");
      if (isOperator) return this.error(token.start, token.end, `a condition is missing before ${quoted(token.text)}`);
      return this.error(token.start, token.end, `expected a condition, found ${quoted(token.text)}`);
    }
    if (last.kind === "symbol" && last.text === "(") {
      if (token.text === ")") return this.error(last.start, token.end, "the group is empty");
      if (token.kind === "end")
        return this.error(last.start, this.text.length, `${quoted(this.text.slice(last.start))} has no closing ')'`);
      if (isOperator) return this.error(token.start, token.end, `a condition is missing before ${quoted(token.text)}`);
      return this.error(token.start, token.end, `expected a condition, found ${quoted(token.text)}`);
    }
    const expected = LOGICAL.has(last.text) ? "a condition" : "a value";
    if (isOperator) return this.error(last.start, last.end, `${expected} is missing after ${quoted(last.text)}`);
    if (token.kind === "ident" && RESERVED.has(token.text))
      return this.error(token.start, token.end, `${quoted(token.text)} is a reserved word`);
    return this.error(token.start, token.end, `expected ${expected}, found ${quoted(token.text)}`);
  }

  atom(token: Token): Node {
    this.position = token.end;
    this.last = token;
    const options = this.offers !== null && token.end === this.text.length ? atomOptions(token.text, this) : [];
    if (options.length) this.offerOnly(this.tokenAt(token.end, false), ...options);
    let condition: Predicate;
    try {
      condition = parseAtom(token.text);
    } catch (error) {
      if (!(error instanceof RuleSyntaxError)) throw error;
      throw this.error(token.start + error.start, token.start + error.end, error.reason);
    }
    const span = { start: token.start, end: token.end };
    return node(condition, span, new Map([["", span]]));
  }

  readingNode(): Node {
    const token = this.take();
    let of: Relative | null, prefix: number;
    try {
      [of, prefix] = relativePrefix(this.text, token.start, token.text);
    } catch (error) {
      if (!(error instanceof RuleSyntaxError)) throw error;
      throw this.error(error.start, error.end, error.reason);
    }
    const concept = token.text.slice(prefix);
    if (!CONCEPT.test(concept))
      throw this.error(token.start + prefix, token.end, `${quoted(concept)} is not a concept key`);
    let at: WaveRef = "view";
    let end = token.end;
    let bare: string | null = token.text;
    const sign = this.peek();
    if (sign.kind === "symbol" && sign.text === "@") {
      this.take();
      [at, end] = this.waveRef(sign);
      bare = null;
    }
    const span = { start: token.start, end };
    return node({ kind: "reading", concept, at, ...relative(of) }, span, new Map([["", span]]), bare);
  }

  waveRef(sign: Token): [WaveRef, number] {
    const start = sign.end;
    let end = start;
    while (end < this.text.length && ALNUM.test(this.text[end])) end += 1;
    const written = this.text.slice(start, end);
    this.position = end;
    if (!written) {
      if (end === this.text.length) this.offerOnly(this.tokenAt(end, false), ...this.waveOptions());
      throw this.error(sign.start, sign.end, "a wave is missing after '@'");
    }
    if (WAVE.test(written)) return [Number(written), end];
    if (written === "view" || written === "first" || written === "last" || written === "previous")
      return [written, end];
    if (RESERVED.has(written))
      throw this.error(start, end, `${quoted(written)} is a reserved word, not a wave variable`);
    if (KEY.test(written)) return [{ var: written }, end];
    throw this.error(start, end, `${quoted(written)} is not a wave`);
  }

  group(): Node {
    const opening = this.peek();
    this.deeper(opening);
    this.take();
    const inner = this.expression();
    const closing = this.peek();
    if (closing.kind === "end")
      throw this.error(opening.start, this.text.length, `${quoted(this.text.slice(opening.start))} has no closing ')'`);
    if (closing.text !== ")") throw this.unexpectedAfterTerm(closing, "')'");
    this.take();
    this.depth -= 1;
    const span = { start: opening.start, end: closing.end };
    const spans = new Map(inner.spans);
    spans.set("", span);
    return node(inner.item, span, spans);
  }

  call(): Node {
    const name = this.take();
    this.deeper(name);
    this.take(); // (
    const first = this.peek();
    let result: Node;
    if (
      AGGREGATES.has(name.text) &&
      (!(FUNCTIONS as readonly string[]).includes(name.text) || (first.kind === "ident" && first.text === "members"))
    ) {
      result = this.aggregate(name);
    } else {
      const args: Node[] = [this.argument()];
      for (;;) {
        const separator = this.peek();
        if (!(separator.kind === "symbol" && separator.text === ",")) break;
        this.take();
        args.push(this.argument());
      }
      const end = this.closeCall(name);
      result = this.function(name, args, { start: name.start, end });
    }
    this.depth -= 1;
    return result;
  }

  argument(): Node {
    const argument = this.expression();
    this.value(argument);
    return argument;
  }

  closeCall(name: Token): number {
    const closing = this.peek();
    if (closing.kind === "end")
      throw this.error(name.start, this.text.length, `${quoted(this.text.slice(name.start))} has no closing ')'`);
    if (closing.kind !== "symbol" || closing.text !== ")")
      throw this.error(closing.start, closing.end, `expected ',' or ')', found ${quoted(closing.text)}`);
    this.take();
    return closing.end;
  }

  function(name: Token, args: Node[], span: Span): Node {
    const fn = name.text as FunctionName;
    const values = args.map((argument) => this.value(argument));
    switch (fn) {
      case "min":
      case "max":
        if (values.length !== 2)
          throw this.error(span.start, span.end, `${name.text} needs two values: ${name.text}(a, b)`);
        break;
      case "abs":
        if (values.length !== 1) throw this.error(span.start, span.end, "abs needs one value: abs(x)");
        break;
      case "round": {
        if (values.length !== 2)
          throw this.error(span.start, span.end, "round needs the number of digits: round(x, 0)");
        const digits = values[1];
        if (digits.kind !== "number" || args[1].bare === null || !Number.isInteger(digits.value))
          throw this.error(args[1].span.start, args[1].span.end, "round needs a whole number of digits");
        break;
      }
    }
    const spans: Spans = new Map([["", span]]);
    args.forEach((argument, index) => under(index, argument.spans, spans));
    return node({ kind: "call", function: fn, arguments: values }, span, spans);
  }

  aggregate(name: Token): Node {
    const aggregate = name.text as Aggregate;
    const members = this.peek();
    if (members.kind !== "ident" || members.text !== "members")
      throw this.error(members.start, members.end, `expected 'members', found ${quoted(members.text)}`);
    this.take();
    const separator = this.peek();
    let where: Predicate | null = null;
    let of: Value | null = null;
    let child: Node | null = null;
    if (aggregate === "count") {
      if (separator.kind === "ident" && separator.text === "where") {
        this.take();
        child = this.expression();
        where = this.predicate(child);
      } else if (separator.kind === "symbol" && separator.text === ",") {
        throw this.error(separator.start, separator.end, "count takes a condition: count(members where …)");
      }
    } else {
      if (separator.kind !== "symbol" || separator.text !== ",")
        throw this.error(separator.start, separator.end, `${name.text} takes a value: ${name.text}(members, x)`);
      this.take();
      child = this.argument();
      of = this.value(child);
    }
    const end = this.closeCall(name);
    const span = { start: name.start, end };
    const spans: Spans = new Map([["", span]]);
    if (child !== null) under(0, child.spans, spans);
    return node({ kind: "members", aggregate, where, of }, span, spans);
  }

  // Households (docs/design/phase6.md §2.2)

  moved(): Node {
    const name = this.take();
    this.deeper(name);
    const opening = this.take();
    const waves: HouseholdWave[] = [];
    const closing = this.peek();
    if (!(closing.kind === "symbol" && closing.text === ")")) {
      waves.push(this.householdWave(opening));
      for (;;) {
        const separator = this.peek();
        if (!(separator.kind === "symbol" && separator.text === ",")) break;
        waves.push(this.householdWave(this.take()));
      }
    }
    const end = this.closeCall(name);
    this.depth -= 1;
    const span = { start: name.start, end };
    if (waves.length !== 2) throw this.error(span.start, span.end, "moved needs two waves: moved(a, b)");
    return node({ kind: "moved", first: waves[0], second: waves[1] }, span, new Map([["", span]]));
  }

  // `INT | VAR | view | previous`, an argument of `moved`.
  householdWave(after: Token): HouseholdWave {
    const token = this.peek();
    this.offerOnly(token, ...this.householdWaveOptions());
    if (token.kind === "number" && WAVE.test(token.text)) {
      this.take();
      return Number(token.text);
    }
    if (token.kind === "ident" && (token.text === "view" || token.text === "previous")) {
      this.take();
      return token.text;
    }
    if (token.kind === "ident" && RESERVED.has(token.text))
      throw this.error(token.start, token.end, `${quoted(token.text)} is a reserved word, not a wave variable`);
    if (token.kind === "ident" && KEY.test(token.text)) {
      this.take();
      return { var: token.text };
    }
    if (token.kind === "end") throw this.error(after.start, after.end, `a wave is missing after ${quoted(after.text)}`);
    throw this.error(token.start, token.end, `expected a wave, found ${quoted(token.text)}`);
  }

  overlap(): Node {
    const name = this.take();
    this.deeper(name);
    this.take(); // (
    const households = [this.household(name)];
    for (;;) {
      const separator = this.peek();
      if (!(separator.kind === "symbol" && separator.text === ",")) break;
      this.take();
      households.push(this.household(name));
    }
    const end = this.closeCall(name);
    this.depth -= 1;
    const span = { start: name.start, end };
    if (households.length !== 2)
      throw this.error(
        span.start,
        span.end,
        "resident_overlap needs two households: resident_overlap(household@a, household@b)",
      );
    return node({ kind: "overlap", first: households[0], second: households[1] }, span, new Map([["", span]]));
  }

  // `household [@ wave]`, an argument of `resident_overlap`; `household` alone
  // is the view wave.
  household(name: Token): HouseholdAt {
    const token = this.peek();
    this.offerOnly(token, { kind: "keyword", words: ["household"] });
    if (token.kind !== "ident" || token.text !== "household") {
      if (token.kind === "end")
        throw this.error(name.start, this.text.length, `${quoted(this.text.slice(name.start))} has no closing ')'`);
      throw this.error(token.start, token.end, `expected household or household@wave, found ${quoted(token.text)}`);
    }
    this.take();
    const sign = this.peek();
    if (!(sign.kind === "symbol" && sign.text === "@")) return { at: "view" };
    this.take();
    if (sign.end === this.text.length) this.offerOnly(this.tokenAt(sign.end, false), ...this.householdWaveOptions());
    const [at] = this.waveRef(sign);
    if (at === "first" || at === "last")
      throw this.error(sign.end, this.position, `${quoted(at)} is not a household wave`);
    return { at };
  }

  // Quantifiers

  quantified(): Node {
    const keyword = this.take();
    this.deeper(keyword);
    const word = this.peek();
    this.offerOnly(word, { kind: "keyword", words: ["wave", "waves"] });
    if (word.kind !== "ident" || (word.text !== "wave" && word.text !== "waves"))
      throw this.error(word.start, word.end, `expected 'wave' or 'waves', found ${quoted(word.text)}`);
    this.take();
    const [variables, constraints] = this.binding(word);
    const colon = this.peek();
    if (colon.kind !== "symbol" || colon.text !== ":")
      throw this.error(colon.start, colon.end, `expected ':' after the waves, found ${quoted(colon.text)}`);
    this.take();
    this.scope.push(variables);
    const body = this.expression();
    this.scope.pop();
    this.depth -= 1;
    const span = { start: keyword.start, end: body.span.end };
    const quantifier: Predicate = {
      kind: keyword.text === "exists" ? "exists" : "every",
      variables,
      constraints,
      body: this.predicate(body),
    };
    return node(quantifier, span, under(0, body.spans, new Map([["", span]])));
  }

  binding(word: Token): [string[], WaveOrder[]] {
    const outer = new Set(this.bound());
    const variables: string[] = [];
    const constraints: WaveOrder[] = [];
    let after = word;
    let firstStart: number | null = null;
    let lastEnd = word.end;
    for (;;) {
      let [left, leftToken] = this.waveTerm(after);
      firstStart ??= leftToken.start;
      lastEnd = leftToken.end;
      declare(left, outer, variables);
      for (;;) {
        const order = this.peek();
        if (!(order.kind === "symbol" && ["<", "<=", "->", ">", ">="].includes(order.text))) break;
        this.take();
        const [right, rightToken] = this.waveTerm(order);
        lastEnd = rightToken.end;
        if (order.text === ">" || order.text === ">=") {
          const flipped = order.text === ">" ? "<" : "<=";
          throw this.error(
            leftToken.start,
            rightToken.end,
            `write the waves in ascending order: ${rightToken.text} ${flipped} ${leftToken.text}`,
          );
        }
        if (order.text === "->" && typeof left === "number" && typeof right === "number") {
          const written = this.text.slice(leftToken.start, rightToken.end);
          throw this.error(
            leftToken.start,
            rightToken.end,
            `${quoted(written)} joins two fixed waves; '->' needs a wave variable`,
          );
        }
        declare(right, outer, variables);
        constraints.push({ left, order: order.text as Order, right });
        [left, leftToken] = [right, rightToken];
      }
      const separator = this.peek();
      if (separator.kind === "symbol" && separator.text === ",") {
        after = this.take();
        continue;
      }
      break;
    }
    if (!variables.length) throw this.error(firstStart ?? lastEnd, lastEnd, "a binder needs a wave variable");
    return [variables, constraints];
  }

  waveTerm(after: Token): [WaveTerm, Token] {
    const token = this.peek();
    if (token.kind === "ident" && token.text === "view") {
      this.take();
      return ["view", token];
    }
    if (token.kind === "ident" && RESERVED.has(token.text))
      throw this.error(token.start, token.end, `${quoted(token.text)} is a reserved word, not a wave variable`);
    if (token.kind === "ident") {
      if (!KEY.test(token.text)) throw this.error(token.start, token.end, `${quoted(token.text)} is not a wave variable`);
      this.take();
      return [{ var: token.text }, token];
    }
    if (token.kind === "number") {
      if (!WAVE.test(token.text)) throw this.error(token.start, token.end, `${quoted(token.text)} is not a wave`);
      this.take();
      return [Number(token.text), token];
    }
    if (token.kind === "end" || OPERATORS.has(token.text)) {
      const what = after.text === "wave" || after.text === "waves" ? "a wave variable" : "a wave";
      throw this.error(after.start, after.end, `${what} is missing after ${quoted(after.text)}`);
    }
    throw this.error(token.start, token.end, `expected a wave variable, found ${quoted(token.text)}`);
  }

  // Definitions

  definition(): [Definition, Spans] {
    const token = this.peek();
    if (token.kind === "ident" && (token.text === "recode" || token.text === "bins"))
      return token.text === "recode" ? this.recode() : this.bins();
    const parsed = this.expression();
    if (isPredicate(parsed.item)) return [{ kind: "flag", predicate: parsed.item }, parsed.spans];
    return [{ kind: "formula", expression: parsed.item }, parsed.spans];
  }

  header(): [Token, string] {
    const keyword = this.take();
    const concept = this.peek();
    if (concept.kind !== "ident" || !CONCEPT.test(concept.text) || RESERVED.has(concept.text)) {
      if (concept.kind === "end")
        throw this.error(keyword.start, keyword.end, `a concept is missing after ${quoted(keyword.text)}`);
      throw this.error(concept.start, concept.end, `${quoted(concept.text)} is not a concept key`);
    }
    this.take();
    const colon = this.peek();
    if (colon.kind !== "symbol" || colon.text !== ":")
      throw this.error(colon.start, colon.end, `expected ':' after ${concept.text}, found ${quoted(colon.text)}`);
    this.take();
    return [keyword, concept.text];
  }

  entry(): [Token, string | null] {
    const key = this.take();
    if (key.kind !== "ident" || !KEY.test(key.text) || RESERVED.has(key.text))
      throw this.error(key.start, key.end, `${quoted(key.text)} is not a state key`);
    let label: string | null = null;
    if (this.peek().kind === "string") label = this.take().text;
    const equals = this.peek();
    if (equals.kind !== "symbol" || equals.text !== "=")
      throw this.error(equals.start, equals.end, `expected '=' after ${key.text}, found ${quoted(equals.text)}`);
    this.take();
    return [key, label];
  }

  recode(): [Definition, Spans] {
    const [keyword, concept] = this.header();
    const groups: Group[] = [];
    const spans: Spans = new Map();
    let end = 0;
    for (;;) {
      const token = this.peek();
      if (!(token.kind === "ident" && token.text !== "drop")) break;
      const [key, label] = this.entry();
      const opening = this.peek();
      if (opening.kind !== "symbol" || opening.text !== "{")
        throw this.error(opening.start, opening.end, `expected a set {…}, found ${quoted(opening.text)}`);
      let states: string[];
      [states, end] = this.states(concept);
      spans.set(String(groups.length), { start: key.start, end });
      groups.push({ key: key.text, label, states });
    }
    if (!groups.length) {
      const token = this.peek();
      if (token.kind === "end") throw this.error(token.start, token.end, "a recode needs at least one group");
      throw this.error(token.start, token.end, `expected a group, found ${quoted(token.text)}`);
    }
    let drop: string[] = [];
    const token = this.peek();
    if (token.kind === "ident" && token.text === "drop") {
      this.take();
      const opening = this.peek();
      if (opening.kind !== "symbol" || opening.text !== "{")
        throw this.error(token.start, token.end, "a set {…} is missing after 'drop'");
      [drop, end] = this.states(concept);
    }
    spans.set("", { start: keyword.start, end });
    return [{ kind: "recode", concept, groups, drop }, spans];
  }

  bins(): [Definition, Spans] {
    const [keyword, concept] = this.header();
    const bins: Bin[] = [];
    const spans: Spans = new Map();
    let end = 0;
    while (this.peek().kind === "ident") {
      const [key, label] = this.entry();
      const equals = this.last as Token;
      let minimum, maximum, upperInclusive;
      [minimum, maximum, upperInclusive, end] = this.range(equals, "a range a..b");
      spans.set(String(bins.length), { start: key.start, end });
      bins.push({ key: key.text, label, minimum, maximum, upperInclusive });
    }
    if (!bins.length) {
      const token = this.peek();
      if (token.kind === "end") throw this.error(token.start, token.end, "bins need at least one bin");
      throw this.error(token.start, token.end, `expected a bin, found ${quoted(token.text)}`);
    }
    spans.set("", { start: keyword.start, end });
    return [{ kind: "bins", concept, bins }, spans];
  }
}

// What may follow a compact atom cut at the cursor: a wave after `@`, a state
// after `:` or `,`, a reason inside `missing(`.
function atomOptions(atom: string, parser: Parser): ExpectedOption[] {
  const colon = atom.indexOf(":");
  const concept = atom.slice(0, colon);
  const expr = atom.slice(colon + 1);
  if (expr.endsWith("@")) return parser.waveOptions();
  if (expr.includes("@")) return [];
  if (expr.startsWith("missing(")) return /[(,]$/.test(expr) ? [{ kind: "reason" }] : [];
  if (!expr) return [{ kind: "state", concept }, { kind: "keyword", words: ["missing"] }];
  return expr.endsWith(",") ? [{ kind: "state", concept }] : [];
}

function digit(text: string, position: number): boolean {
  return position < text.length && DIGIT.test(text[position]);
}

function wordEnd(text: string, start: number): number {
  let end = start;
  while (end < text.length && WORD.test(text[end])) end += 1;
  return end;
}

// Adds `spans` under child `index` to `into`, and returns `into`.
function under(index: number, spans: Spans, into: Spans): Spans {
  for (const [path, span] of spans) into.set(path ? `${index}.${path}` : String(index), span);
  return into;
}

function declare(term: WaveTerm, outer: Set<string>, variables: string[]): void {
  if (typeof term === "object" && !outer.has(term.var) && !variables.includes(term.var))
    variables.push(term.var);
}

// `children` with each child of `kind` replaced by its own children.
function spliced(kind: "and" | "or", children: Predicate[]): Predicate[] {
  return children.flatMap((child) => (child.kind === kind ? (child as And | Or).children : [child]));
}

// Every wave variable the predicate binds or names.
function names(predicate: Predicate): string[] {
  switch (predicate.kind) {
    case "and":
    case "or":
      return predicate.children.flatMap(names);
    case "not":
      return names(predicate.child);
    case "exists":
    case "every":
      return [
        ...predicate.variables,
        ...predicate.constraints.flatMap(({ left, right }) =>
          [left, right].flatMap((term) => (typeof term === "object" ? [term.var] : [])),
        ),
        ...names(predicate.body),
      ];
    case "in":
    case "range":
    case "missing":
      return typeof predicate.at === "object" ? [predicate.at.var] : [];
    case "compare":
      return [...valueNames(predicate.left), ...valueNames(predicate.right)];
    case "moved":
      return [predicate.first, predicate.second].flatMap((at) => (typeof at === "object" ? [at.var] : []));
  }
}

function valueNames(value: Value): string[] {
  switch (value.kind) {
    case "reading":
      return typeof value.at === "object" ? [value.at.var] : [];
    case "number":
      return [];
    case "arithmetic":
      return [...valueNames(value.left), ...valueNames(value.right)];
    case "call":
      return value.arguments.flatMap(valueNames);
    case "members":
      return [
        ...(value.where === null ? [] : names(value.where)),
        ...(value.of === null ? [] : valueNames(value.of)),
      ];
    case "overlap":
      return [value.first.at, value.second.at].flatMap((at) => (typeof at === "object" ? [at.var] : []));
  }
}

// `w` (or `w1`…`wN` for consecutive waves), skipping names already bound or
// used in `body`.
function fresh(body: Predicate, bound: string[], count: number): string[] {
  const used = new Set([...bound, ...names(body)]);
  if (count === 1) {
    const candidates = ["w", ...Array.from({ length: 63 }, (_, index) => `w${index + 1}`)];
    return [candidates.find((name) => !used.has(name)) as string];
  }
  const chosen: string[] = [];
  for (let number = 1; chosen.length < count; number += 1)
    if (!used.has(`w${number}`)) chosen.push(`w${number}`);
  return chosen;
}

// `predicate` with every view wave reference, in readings and in binders,
// replaced by the variable `name`.
function replaceView(predicate: Predicate, name: string): Predicate {
  const at = <T extends WaveRef>(reference: T): T | { var: string } =>
    reference === "view" ? { var: name } : reference;
  const value = (item: Value): Value => {
    switch (item.kind) {
      case "reading":
        return { ...item, at: at(item.at) };
      case "number":
        return item;
      case "arithmetic":
        return { ...item, left: value(item.left), right: value(item.right) };
      case "call":
        return { ...item, arguments: item.arguments.map(value) };
      case "members":
        return {
          ...item,
          where: item.where === null ? null : walk(item.where),
          of: item.of === null ? null : value(item.of),
        };
      case "overlap":
        return { ...item, first: { at: at(item.first.at) }, second: { at: at(item.second.at) } };
    }
  };
  const walk = (item: Predicate): Predicate => {
    switch (item.kind) {
      case "and":
      case "or":
        return { ...item, children: item.children.map(walk) };
      case "not":
        return { ...item, child: walk(item.child) };
      case "exists":
      case "every":
        return {
          ...item,
          constraints: item.constraints.map((constraint) => ({
            left: at(constraint.left),
            order: constraint.order,
            right: at(constraint.right),
          })),
          body: walk(item.body),
        };
      case "in":
      case "range":
      case "missing":
        return { ...item, at: at(item.at) };
      case "compare":
        return { ...item, left: value(item.left), right: value(item.right) };
      case "moved":
        return { ...item, first: at(item.first), second: at(item.second) };
    }
  };
  return walk(predicate);
}

// The first wave variable no enclosing quantifier binds, with the span of its
// name in `text`.
function freeVariable(
  predicate: Predicate,
  path: string,
  bound: Set<string>,
  spans: Spans,
  text: string,
): [string, Span] | null {
  const child = (index: number) => (path ? `${path}.${index}` : String(index));
  switch (predicate.kind) {
    case "and":
    case "or":
      for (const [index, item] of predicate.children.entries()) {
        const found = freeVariable(item, child(index), bound, spans, text);
        if (found !== null) return found;
      }
      return null;
    case "not":
      return freeVariable(predicate.child, child(0), bound, spans, text);
    case "exists":
    case "every": {
      const inner = new Set([...bound, ...predicate.variables]);
      for (const { left, right } of predicate.constraints)
        for (const term of [left, right])
          if (typeof term === "object" && !inner.has(term.var))
            return [term.var, nameSpan(term.var, spans.get(path), text, "")];
      return freeVariable(predicate.body, child(0), inner, spans, text);
    }
    default:
      for (const name of names(predicate))
        if (!bound.has(name)) return [name, nameSpan(name, spans.get(path), text, "@")];
      return null;
  }
}

// Where `name` is written (after `prefix`) inside `within`; all of `within` if
// it can't be found.
function nameSpan(name: string, within: Span | undefined, text: string, prefix: string): Span {
  const { start, end } = within ?? { start: 0, end: text.length };
  let position = start;
  for (;;) {
    const found = text.slice(0, end).indexOf(prefix + name, position);
    if (found < 0) return { start, end };
    const after = found + prefix.length + name.length;
    if (after >= text.length || !ALNUM.test(text[after])) return { start: found + prefix.length, end: after };
    position = found + 1;
  }
}
