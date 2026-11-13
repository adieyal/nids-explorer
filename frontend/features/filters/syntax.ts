// The URL filter syntax `<concept>:<expr>[@<wave>]` (docs/adr/0004). It mirrors
// explorer/modules/rules/domain/syntax.py exactly; both are tested against
// tests/fixtures/filter_syntax_cases.json.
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
export type Filter = InStates | InRange | IsMissing;

const KEY = /^[a-z][a-z0-9_]*$/;
const CONCEPT = /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?$/;
const STATE = /^([a-z][a-z0-9_]*|0|-?[1-9][0-9]*)$/;
const NUMBER = /^-?[0-9]+(\.[0-9]+)?$/;
const WAVE = /^[0-9]+$/;

// A filter that cannot be parsed; `fragment` is the offending text within `text`.
export class FilterSyntaxError extends Error {
  constructor(
    readonly text: string,
    readonly fragment: string,
    reason: string,
  ) {
    super(`filter '${text}': ${reason}`);
    this.name = "FilterSyntaxError";
  }
}

export function parseFilter(text: string): Filter {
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

export function formatFilter(filter: Filter): string {
  let expr: string;
  switch (filter.kind) {
    case "in":
      expr = filter.states.join(",");
      break;
    case "range": {
      const lower =
        filter.minimum === null ? "" : formatNumber(filter.minimum);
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
