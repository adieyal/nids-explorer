// The compact condition atom of the rule language: phase 4's `f=` condition
// (docs/design/phase4.md §1.2), extended so that `@` may name a wave variable,
// `first` or `last` (docs/design/phase5.md §1.2). It mirrors
// explorer/modules/language/domain/compact.py.
//
// A condition is `<concept>:<expr>[@<wave>]`. `<concept>` is a curated key
// (`marital_status`) or an automatic one (`adult.a_marstt`). State keys are
// words (`married`) or, for automatic concepts, source codes (`1`, `-2`).
// `<expr>` is `s1,s2` (states), `a..b` (inclusive), `a..<b` (exclusive upper),
// `..b`, `a..`, `..<b`, `missing` or `missing(r1,r2)`. Numbers are decimals and
// may be negative; formatting writes them canonically.
import { FilterSyntaxError, RuleSyntaxError, quoted } from "./spans";
import type { Filter, InRange, Relative, WaveRef } from "./types";

export const KEY = /^[a-z][a-z0-9_]*$/;
export const CONCEPT = /^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)?$/;
export const STATE = /^([a-z][a-z0-9_]*|0|-?[1-9][0-9]*)$/;
const NUMBER = /^-?[0-9]+(\.[0-9]+)?$/;
export const WAVE = /^[0-9]+$/;
// Never concept keys, wave variables or state keys of curated or user concepts
// (docs/design/phase5.md §1.2).
export const RESERVED: ReadonlySet<string> = new Set(
  (
    "and or not in is missing exists every wave waves any consecutive first " +
    "last view members where count sum mean min max abs round recode bins " +
    "drop define true false mother father partner moved resident_overlap " +
    "household previous"
  ).split(" "),
);
export const RELATIVES: readonly Relative[] = ["mother", "father", "partner"];

// A `mother.`, `father.` or `partner.` prefix of the key `written` (at `start`
// in `text`): the relative and the length of the prefix, or `[null, 0]`. A
// relative's relative is a RuleSyntaxError (docs/design/phase6.md §2.2).
export function relativePrefix(text: string, start: number, written: string): [Relative | null, number] {
  const [word, dot, rest] = partition(written, ".");
  if (!dot || !(RELATIVES as readonly string[]).includes(word)) return [null, 0];
  const [second, secondDot] = partition(rest, ".");
  if (secondDot && (RELATIVES as readonly string[]).includes(second)) {
    const offset = start + word.length + 1;
    throw new RuleSyntaxError(
      text,
      offset,
      offset + second.length,
      `a relative's relative can't be read; write ${word}.${rest.slice(second.length + 1)}`,
    );
  }
  return [word as Relative, word.length + 1];
}

// The concept key as written, with the relative's prefix: `mother.age`.
export function relativeKey(concept: string, of: Relative | undefined): string {
  return of === undefined ? concept : `${of}.${concept}`;
}

// Parses one condition on its own, as phase 4 did; throws FilterSyntaxError,
// which also refuses a wave variable, since no quantifier can bind it.
export function parseFilter(text: string): Filter {
  let filter: Filter;
  try {
    filter = parseAtom(text);
  } catch (error) {
    if (!(error instanceof RuleSyntaxError)) throw error;
    throw new FilterSyntaxError(text, error.start, error.end, error.reason);
  }
  if (typeof filter.at === "object")
    throw new FilterSyntaxError(
      text,
      text.length - filter.at.var.length,
      text.length,
      `wave variable ${quoted(filter.at.var)} is not bound by exists or every`,
    );
  return filter;
}

// Parses one condition atom; a RuleSyntaxError gives offsets within `text`.
export function parseAtom(text: string): Filter {
  const [written, colon, rest] = partition(text, ":");
  if (!colon)
    throw new RuleSyntaxError(text, 0, text.length, "expected '<concept>:<condition>'");
  const [of, prefix] = relativePrefix(text, 0, written);
  const concept = written.slice(prefix);
  if (!CONCEPT.test(concept))
    throw new RuleSyntaxError(
      text,
      prefix,
      written.length,
      `${quoted(concept)} is not a concept key`,
    );
  const [expr, atSign, waveText] = partition(rest, "@");
  const exprStart = written.length + 1;
  let at: WaveRef = "view";
  if (atSign) at = wave(text, waveText, exprStart + expr.length + 1);
  if (!expr) throw new RuleSyntaxError(text, 0, text.length, "the condition is empty");
  // `of` is set only for a relative, so documents without it keep their shape.
  const relative = of === null ? {} : { of };
  if (expr === "missing") return { kind: "missing", concept, reasons: [], at, ...relative };
  if (expr.startsWith("missing(")) {
    if (!expr.endsWith(")"))
      throw new RuleSyntaxError(
        text,
        exprStart,
        exprStart + expr.length,
        `${quoted(expr)} is missing its closing ')'`,
      );
    const listed = expr.slice("missing(".length, -1);
    return {
      kind: "missing",
      concept,
      reasons: keys(text, listed, exprStart + "missing(".length, "missing reason", KEY),
      at,
      ...relative,
    };
  }
  if (expr.includes("..")) return { ...range(text, concept, expr, exprStart, at), ...relative };
  return { kind: "in", concept, states: keys(text, expr, exprStart, "state", STATE), at, ...relative };
}

function wave(text: string, written: string, start: number): WaveRef {
  if (WAVE.test(written)) return Number(written);
  if (written === "first" || written === "last" || written === "previous") return written;
  if (KEY.test(written) && !RESERVED.has(written)) return { var: written };
  throw new RuleSyntaxError(
    text,
    start,
    start + written.length,
    `${quoted(written)} is not a wave number`,
  );
}

export function formatFilter(filter: Filter): string {
  let expr: string;
  switch (filter.kind) {
    case "in":
      expr = filter.states.join(",");
      break;
    case "range":
      expr = formatBounds(filter.minimum, filter.maximum, filter.upperInclusive);
      break;
    case "missing":
      expr = filter.reasons.length ? `missing(${filter.reasons.join(",")})` : "missing";
      break;
  }
  return `${relativeKey(filter.concept, filter.of)}:${expr}${waveSuffix(filter.at)}`;
}

export function formatBounds(
  minimum: number | null,
  maximum: number | null,
  upperInclusive: boolean,
): string {
  const lower = minimum === null ? "" : formatNumber(minimum);
  const upper =
    maximum === null ? "" : (upperInclusive ? "" : "<") + formatNumber(maximum);
  return `${lower}..${upper}`;
}

// How a wave reference is written after a reading or atom; the view wave is
// not written.
export function waveSuffix(at: WaveRef): string {
  if (at === "view") return "";
  return `@${typeof at === "object" ? at.var : at}`;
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
  start: number,
  what: string,
  pattern: RegExp,
): string[] {
  const values = listed.split(",");
  let offset = start;
  for (const value of values) {
    if (!value)
      throw new RuleSyntaxError(
        text,
        start,
        start + listed.length,
        `the ${what} list ${quoted(listed)} has an empty entry`,
      );
    if (!pattern.test(value))
      throw new RuleSyntaxError(
        text,
        offset,
        offset + value.length,
        `${quoted(value)} is not a ${what} key`,
      );
    offset += value.length + 1;
  }
  return values;
}

function range(
  text: string,
  concept: string,
  expr: string,
  start: number,
  at: WaveRef,
): InRange {
  const [low, , written] = partition(expr, "..");
  let high = written,
    highStart = start + low.length + 2;
  const upperInclusive = !high.startsWith("<");
  if (!upperInclusive) {
    high = high.slice(1);
    highStart += 1;
    if (!high)
      throw new RuleSyntaxError(
        text,
        start,
        start + expr.length,
        `${quoted(expr)} needs an upper bound after '<'`,
      );
  }
  if (!low && !high)
    throw new RuleSyntaxError(
      text,
      start,
      start + expr.length,
      `${quoted(expr)} needs at least one bound`,
    );
  return {
    kind: "range",
    concept,
    minimum: bound(text, low, start),
    maximum: bound(text, high, highStart),
    upperInclusive,
    at,
  };
}

function bound(text: string, written: string, start: number): number | null {
  if (!written) return null;
  if (!NUMBER.test(written))
    throw new RuleSyntaxError(
      text,
      start,
      start + written.length,
      `${quoted(written)} is not a number`,
    );
  return Number(written);
}
