// The structure of one filter chip (docs/design/phase4.md §1.6). A chip is one
// `f=` value. It is editable with the chip controls when it is an OR of
// literals, a literal being a condition or a negated condition
// (`[!]c1|[!]c2|…`); any other shape is edited as text.
import {
  formatExpression,
  formatFilters,
  formatReadable,
  parseFilters,
  type Filter as Condition,
  type Predicate,
} from "@/features/language";

export type Literal = { negated: boolean; condition: Condition };

// A literal's condition is a phase 4 one: a compact atom at the viewed wave
// or a fixed wave, the waves the chip controls offer.
function literal(predicate: Predicate): Literal | null {
  const negated = predicate.kind === "not",
    condition = negated ? predicate.child : predicate;
  return isAtom(condition) &&
    (condition.at === "view" || typeof condition.at === "number")
    ? { negated, condition }
    : null;
}

function isAtom(predicate: Predicate): predicate is Condition {
  return ["in", "range", "missing"].includes(predicate.kind);
}

// The chip's literals, or null when it is not an OR of literals.
export function literalsOf(predicate: Predicate): Literal[] | null {
  const terms = predicate.kind === "or" ? predicate.children : [predicate],
    literals = terms.map(literal);
  return literals.every((item) => item !== null) ? literals : null;
}

// The `f=` value of a chip's literals; at least one is required.
export function formatLiterals(literals: readonly Literal[]): string {
  const terms: Predicate[] = literals.map(({ negated, condition }) =>
    negated ? { kind: "not", child: condition } : condition,
  );
  if (!terms.length) throw new Error("A filter needs at least one condition.");
  return formatExpression(
    terms.length === 1 ? terms[0] : { kind: "or", children: terms },
  );
}

// Every condition atom in the predicate, quantifier bodies included, in
// reading order; comparisons and `moved` have none.
export function conditionsOf(predicate: Predicate): Condition[] {
  switch (predicate.kind) {
    case "and":
    case "or":
      return predicate.children.flatMap(conditionsOf);
    case "not":
      return conditionsOf(predicate.child);
    case "exists":
    case "every":
      return conditionsOf(predicate.body);
    case "compare":
    case "moved":
      return [];
    default:
      return [predicate];
  }
}

// The `f=` values that replace a chip edited as text: one expression, whose
// top-level ANDs become separate chips. Throws FilterSyntaxError.
export function textsFromExpression(text: string): string[] {
  const parsed = parseFilters([text]);
  if (!parsed) throw new Error("A filter needs at least one condition.");
  return formatFilters(parsed);
}

// Comparisons with a missing value are unknown, and NOT keeps unknown, so a
// negated comparison never selects people with no record (ADR 0004).
// `missing` conditions are never unknown, so their negation needs no note.
export const NOT_NOTE = "people with no record are excluded";

const QUANTIFIERS: Predicate["kind"][] = ["exists", "every"];

// A predicate in words: "not Employment status: Employed (people with no
// record are excluded) or Age < 18". `label` names one condition. A compound
// inside a compound of the other kind, or under "not", is parenthesised.
export function predicateLabel(
  predicate: Predicate,
  label: (condition: Condition) => string,
): string {
  const operand = (child: Predicate, grouped: Predicate["kind"][]) => {
    const text = predicateLabel(child, label);
    return grouped.includes(child.kind) ? `(${text})` : text;
  };
  switch (predicate.kind) {
    case "and":
      return predicate.children
        .map((child) => operand(child, ["or", ...QUANTIFIERS]))
        .join(" and ");
    case "or":
      return predicate.children
        .map((child) => operand(child, ["and", ...QUANTIFIERS]))
        .join(" or ");
    case "not": {
      const text = `not ${operand(predicate.child, ["and", "or", ...QUANTIFIERS])}`,
        compares =
          predicate.child.kind !== "not" &&
          conditionsOf(predicate.child).some((item) => item.kind !== "missing");
      return compares ? `${text} (${NOT_NOTE})` : text;
    }
    case "exists":
    case "every":
    case "compare":
    case "moved":
      // Chips have no words for these; they show the readable rule text.
      return formatReadable(predicate);
    default:
      return label(predicate);
  }
}
