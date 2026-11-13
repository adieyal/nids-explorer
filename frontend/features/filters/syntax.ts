// The URL filter syntax (docs/adr/0004, docs/design/phase4.md §1.2). It mirrors
// explorer/modules/rules/domain/syntax.py exactly; both are tested against
// tests/fixtures/filter_syntax_cases.json.
//
// One `f=` value is an expression: conditions combined with `|` (or, loosest),
// `;` (and) and `!` (not, tightest), grouped by `( )`. A condition is
// `<concept>:<expr>[@<wave>]`.
//
// `<concept>` is a curated key (`marital_status`) or an automatic one
// (`adult.a_marstt`). State keys are words (`married`) or, for automatic
// concepts, source codes (`1`, `-2`).
//
// `<expr>` is `s1,s2` (states), `a..b` (inclusive), `a..<b` (exclusive upper),
// `..b`, `a..`, `..<b`, `missing` or `missing(r1,r2)`. Numbers are decimals and
// may be negative; formatting writes them canonically.

// The wave a condition reads: the viewed wave, or a fixed wave number.
export type WaveRef = "view" | number;

export type InStates = {
  kind: "in";
  concept: string;
  states: string[];
  at: WaveRef;
};
// The lower bound is inclusive; `null` is an open bound.
export type InRange = {
  kind: "range";
  concept: string;
  minimum: number | null;
  maximum: number | null;
  upperInclusive: boolean;
  at: WaveRef;
};
// No reasons means missing for any reason.
export type IsMissing = {
  kind: "missing";
  concept: string;
  reasons: string[];
  at: WaveRef;
};
export type Condition = InStates | InRange | IsMissing;
// The old name of `Condition`, kept until callers move.
export type Filter = Condition;
export type And = { kind: "and"; children: Predicate[] };
export type Or = { kind: "or"; children: Predicate[] };
export type Not = { kind: "not"; child: Predicate };
// The same shape as the stored JSON document.
export type Predicate = And | Or | Not | Condition;

const KEY = /^[a-z][a-z0-9_]*$/;
const CONCEPT = /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?$/;
const STATE = /^([a-z][a-z0-9_]*|0|-?[1-9][0-9]*)$/;
const NUMBER = /^-?[0-9]+(\.[0-9]+)?$/;
const WAVE = /^[0-9]+$/;
// Groups plus `!` nested in one expression.
const MAX_DEPTH = 16;
const STOPS = "|;()";

// A filter that cannot be parsed; `fragment` is the offending text within `text`.
export class FilterSyntaxError extends Error {
  constructor(
    readonly text: string,
    readonly fragment: string,
    readonly reason: string,
  ) {
    super(`filter '${text}': ${reason}`);
    this.name = "FilterSyntaxError";
  }
}

// Parses URL filters into one AND whose children are never ANDs; `null` when
// there are no filters.
export function parseFilters(texts: readonly string[]): And | null {
  const children = spliced("and", texts.map(parseExpression));
  return children.length ? { kind: "and", children } : null;
}

// Parses one `f=` value, normalised: a one-term group is that term, and an AND
// in an AND (or an OR in an OR) is spliced into it.
export function parseExpression(text: string): Predicate {
  const parser = new Parser(text);
  const predicate = parser.expression(0, null);
  if (parser.position < text.length)
    throw new FilterSyntaxError(text, ")", "')' has no matching '('");
  return predicate;
}

// Recursive descent over one `f=` value; `position` is the next unread
// character.
class Parser {
  position = 0;

  constructor(readonly text: string) {}

  peek(): string {
    return this.text.charAt(this.position);
  }

  // `group` is where the enclosing `(` is, `null` at the top level.
  expression(depth: number, group: number | null): Predicate {
    const children = [this.conjunction(depth, group, null)];
    while (this.peek() === "|") {
      this.position += 1;
      children.push(this.conjunction(depth, group, "|"));
    }
    return children.length === 1
      ? children[0]
      : { kind: "or", children: spliced("or", children) };
  }

  conjunction(
    depth: number,
    group: number | null,
    after: string | null,
  ): Predicate {
    const children = [this.term(depth, group, after)];
    while (this.peek() === ";") {
      this.position += 1;
      children.push(this.term(depth, group, ";"));
    }
    return children.length === 1
      ? children[0]
      : { kind: "and", children: spliced("and", children) };
  }

  // `after` is the operator just read, `null` at the start of the text or of
  // a group.
  term(depth: number, group: number | null, after: string | null): Predicate {
    const start = this.position;
    const next = this.peek();
    if (
      ["", "|", ";", ")"].includes(next) &&
      (next || after !== null || group !== null)
    )
      throw this.missingTerm(next, group, after);
    let predicate: Predicate;
    if (next === "!" || next === "(") {
      if (depth === MAX_DEPTH)
        throw new FilterSyntaxError(
          this.text,
          next,
          `groups and negations nest at most ${MAX_DEPTH} deep`,
        );
      this.position += 1;
      if (next === "!") {
        predicate = { kind: "not", child: this.term(depth + 1, group, "!") };
      } else {
        predicate = this.expression(depth + 1, start);
        if (this.peek() !== ")") throw this.unclosed(start);
        this.position += 1;
      }
    } else {
      predicate = this.condition();
    }
    this.checkTermEnds();
    return predicate;
  }

  missingTerm(
    next: string,
    group: number | null,
    after: string | null,
  ): FilterSyntaxError {
    if (after !== null)
      return new FilterSyntaxError(
        this.text,
        after,
        `a condition is missing after '${after}'`,
      );
    if (next === "|" || next === ";")
      return new FilterSyntaxError(
        this.text,
        next,
        `a condition is missing before '${next}'`,
      );
    if (next === ")")
      return group === null
        ? new FilterSyntaxError(this.text, ")", "')' has no matching '('")
        : new FilterSyntaxError(this.text, "()", "the group is empty");
    // An empty text at the top level is a condition error, never this.
    if (group === null) throw new Error("no term is missing");
    return this.unclosed(group);
  }

  unclosed(group: number): FilterSyntaxError {
    const fragment = this.text.slice(group);
    return new FilterSyntaxError(
      this.text,
      fragment,
      `'${fragment}' has no closing ')'`,
    );
  }

  // Scans to the first `|`, `;`, `(` or `)`; a `(` right after `:missing`
  // opens the reason list instead.
  condition(): Condition {
    const start = this.position;
    for (;;) {
      while (this.peek() && !STOPS.includes(this.peek())) this.position += 1;
      if (
        this.peek() === "(" &&
        this.text.slice(start, this.position).endsWith(":missing")
      ) {
        const closing = this.text.indexOf(")", this.position);
        this.position = closing < 0 ? this.text.length : closing + 1;
        continue;
      }
      break;
    }
    try {
      return parseFilter(this.text.slice(start, this.position));
    } catch (error) {
      if (!(error instanceof FilterSyntaxError)) throw error;
      throw new FilterSyntaxError(this.text, error.fragment, error.reason);
    }
  }

  // A complete term is followed by an operator, a `)` or the end of the text.
  checkTermEnds(): void {
    const next = this.peek();
    if (next === "(")
      throw new FilterSyntaxError(
        this.text,
        "(",
        "'(' follows a complete condition",
      );
    if (next && !"|;)".includes(next)) {
      let end = this.position;
      while (end < this.text.length && !STOPS.includes(this.text[end]))
        end += 1;
      const stray = this.text.slice(this.position, end);
      throw new FilterSyntaxError(
        this.text,
        stray,
        `'${stray}' follows a closed group`,
      );
    }
  }
}

// `children` with each child of `kind` replaced by its own children.
function spliced(kind: "and" | "or", children: Predicate[]): Predicate[] {
  return children.flatMap((child) =>
    (child.kind === "and" || child.kind === "or") && child.kind === kind
      ? child.children
      : [child],
  );
}

export function parseFilter(text: string): Condition {
  const [concept, colon, rest] = partition(text, ":");
  if (!colon)
    throw new FilterSyntaxError(text, text, "expected '<concept>:<condition>'");
  if (!CONCEPT.test(concept))
    throw new FilterSyntaxError(
      text,
      concept,
      `'${concept}' is not a concept key`,
    );
  const [expr, atSign, waveText] = partition(rest, "@");
  let at: WaveRef = "view";
  if (atSign) {
    if (!WAVE.test(waveText))
      throw new FilterSyntaxError(
        text,
        waveText,
        `'${waveText}' is not a wave number`,
      );
    at = Number(waveText);
  }
  if (!expr) throw new FilterSyntaxError(text, text, "the condition is empty");
  if (expr === "missing") return { kind: "missing", concept, reasons: [], at };
  if (expr.startsWith("missing(")) {
    if (!expr.endsWith(")"))
      throw new FilterSyntaxError(
        text,
        expr,
        `'${expr}' is missing its closing ')'`,
      );
    const listed = expr.slice("missing(".length, -1);
    return {
      kind: "missing",
      concept,
      reasons: keys(text, listed, "missing reason", KEY),
      at,
    };
  }
  if (expr.includes("..")) return range(text, concept, expr, at);
  return { kind: "in", concept, states: keys(text, expr, "state", STATE), at };
}

// Writes an AND as URL filters, one per child, with nested ANDs spliced; an
// empty AND or OR throws.
export function formatFilters(predicate: And): string[] {
  return predicate.children.flatMap((child) =>
    child.kind === "and" ? formatFilters(child) : [formatExpression(child)],
  );
}

// One `f=` value; a compound inside a compound of the other kind, or under
// `!`, is parenthesised.
export function formatExpression(predicate: Predicate): string {
  switch (predicate.kind) {
    case "and":
      return nonEmpty(predicate.children, "an AND")
        .map((child) => operand(child, ["or"]))
        .join(";");
    case "or":
      return nonEmpty(predicate.children, "an OR")
        .map((child) => operand(child, ["and"]))
        .join("|");
    case "not":
      return `!${operand(predicate.child, ["and", "or"])}`;
    default:
      return formatFilter(predicate);
  }
}

function operand(predicate: Predicate, grouped: string[]): string {
  const written = formatExpression(predicate);
  return grouped.includes(predicate.kind) ? `(${written})` : written;
}

function nonEmpty(children: Predicate[], what: string): Predicate[] {
  if (!children.length) throw new Error(`${what} needs at least one condition`);
  return children;
}

export function formatFilter(filter: Condition): string {
  let expr: string;
  switch (filter.kind) {
    case "in":
      expr = filter.states.join(",");
      break;
    case "range": {
      const lower = filter.minimum === null ? "" : formatNumber(filter.minimum);
      const upper =
        filter.maximum === null
          ? ""
          : (filter.upperInclusive ? "" : "<") + formatNumber(filter.maximum);
      expr = `${lower}..${upper}`;
      break;
    }
    case "missing":
      expr = filter.reasons.length
        ? `missing(${filter.reasons.join(",")})`
        : "missing";
      break;
  }
  return `${filter.concept}:${expr}${filter.at === "view" ? "" : `@${filter.at}`}`;
}

// Writes a number as Python's `format_number` does: integers in full, other
// values as the shortest round-tripping decimal, never in exponent form.
export function formatNumber(value: number): string {
  if (Number.isInteger(value)) return BigInt(value).toString();
  if (!Number.isFinite(value)) return value > 0 ? "Infinity" : "-Infinity";
  const [mantissa, exponentText] = Math.abs(value).toExponential().split("e");
  const digits = mantissa.replace(".", ""),
    exponent = Number(exponentText),
    sign = value < 0 ? "-" : "";
  if (exponent < 0) return `${sign}0.${"0".repeat(-exponent - 1)}${digits}`;
  // A non-integer has more significant digits than integer places.
  return `${sign}${digits.slice(0, exponent + 1)}.${digits.slice(exponent + 1)}`;
}

function partition(text: string, separator: string): [string, boolean, string] {
  const at = text.indexOf(separator);
  return at < 0
    ? [text, false, ""]
    : [text.slice(0, at), true, text.slice(at + separator.length)];
}

function keys(
  text: string,
  listed: string,
  what: string,
  pattern: RegExp,
): string[] {
  const values = listed.split(",");
  for (const value of values) {
    if (!value)
      throw new FilterSyntaxError(
        text,
        listed,
        `the ${what} list '${listed}' has an empty entry`,
      );
    if (!pattern.test(value))
      throw new FilterSyntaxError(
        text,
        value,
        `'${value}' is not a ${what} key`,
      );
  }
  return values;
}

function range(
  text: string,
  concept: string,
  expr: string,
  at: WaveRef,
): InRange {
  const [low, , written] = partition(expr, "..");
  const upperInclusive = !written.startsWith("<");
  const high = upperInclusive ? written : written.slice(1);
  if (!upperInclusive && !high)
    throw new FilterSyntaxError(
      text,
      expr,
      `'${expr}' needs an upper bound after '<'`,
    );
  if (!low && !high)
    throw new FilterSyntaxError(
      text,
      expr,
      `'${expr}' needs at least one bound`,
    );
  return {
    kind: "range",
    concept,
    minimum: bound(text, low),
    maximum: bound(text, high),
    upperInclusive,
    at,
  };
}

function bound(text: string, written: string): number | null {
  if (!written) return null;
  if (!NUMBER.test(written))
    throw new FilterSyntaxError(text, written, `'${written}' is not a number`);
  return Number(written);
}
