// The two canonical text styles of the rule language (docs/design/phase5.md
// §1.5), mirroring explorer/modules/language/domain/formatting.py.
//
// The compact style is phase 4's `f=` syntax extended to every node; the
// readable style uses words, spaces and line breaks. Parsing either canonical
// text gives back the same tree. A compound inside a compound of the other
// kind, or under `not`, is parenthesised; so is a quantifier that is an
// operand of `and`, `or` or `not`; arithmetic is parenthesised only where
// precedence requires it.
import { STATE, formatBounds, formatFilter, formatNumber, relativeKey, waveSuffix } from "./compact";
import type {
  And,
  Definition,
  Every,
  Exists,
  Filter,
  HouseholdAt,
  HouseholdWave,
  Not,
  Operator,
  Or,
  Predicate,
  Relation,
  Value,
  WaveOrder,
  WaveTerm,
} from "./types";

const LINE = 80;
const PRECEDENCE: Record<Operator, number> = { "+": 1, "-": 1, "*": 2, "/": 2 };

// Writes an AND as URL filters, one compact text per child, with nested ANDs
// spliced; an empty AND or OR throws.
export function formatFilters(predicate: And): string[] {
  return predicate.children.flatMap((child) =>
    child.kind === "and" ? formatFilters(child) : [formatCompact(child)],
  );
}

// One compact text (an `f=` value).
export function formatCompact(predicate: Predicate): string {
  return new Writer(true).predicate(predicate);
}

// The phase 4 name of formatCompact.
export const formatExpression = formatCompact;

// The readable text. When the one-line text exceeds 80 characters, a
// top-level AND or OR puts each operand on its own line with the operator
// leading, and a top-level quantifier puts its body on the next line, indented
// two spaces; nested nodes stay on one line.
export function formatReadable(predicate: Predicate): string {
  const writer = new Writer(false);
  const oneLine = writer.predicate(predicate);
  if (oneLine.length <= LINE) return oneLine;
  switch (predicate.kind) {
    case "and":
    case "or": {
      const [first, ...rest] = predicate.children.map((child) => writer.operand(child, predicate));
      return [first, ...rest.map((operand) => `${predicate.kind} ${operand}`)].join("\n");
    }
    case "exists":
    case "every":
      return `${writer.binder(predicate)}:\n  ${writer.predicate(predicate.body)}`;
    default:
      return oneLine;
  }
}

// The readable text of a definition; recode and bins put each group or bin on
// its own line.
export function formatDefinition(definition: Definition): string {
  switch (definition.kind) {
    case "formula":
      return new Writer(false).value(definition.expression);
    case "flag":
      return formatReadable(definition.predicate);
    case "recode":
      return [
        `recode ${definition.concept}:`,
        ...definition.groups.map(
          (group) => `  ${group.key}${label(group.label)} = {${group.states.join(", ")}}`,
        ),
        ...(definition.drop.length ? [`  drop {${definition.drop.join(", ")}}`] : []),
      ].join("\n");
    case "bins":
      return [
        `bins ${definition.concept}:`,
        ...definition.bins.map(
          (bin) =>
            `  ${bin.key}${label(bin.label)} = ${formatBounds(bin.minimum, bin.maximum, bin.upperInclusive)}`,
        ),
      ].join("\n");
  }
}

function label(text: string | null): string {
  if (text === null) return "";
  return ` "${text.replaceAll("\\", "\\\\").replaceAll('"', '\\"')}"`;
}

class Writer {
  readonly space: string;
  readonly comma: string;

  constructor(readonly compact: boolean) {
    this.space = compact ? "" : " ";
    this.comma = compact ? "," : ", ";
  }

  predicate(predicate: Predicate): string {
    switch (predicate.kind) {
      case "and":
        return nonEmpty(predicate.children, "an AND")
          .map((child) => this.operand(child, predicate))
          .join(this.compact ? ";" : " and ");
      case "or":
        return nonEmpty(predicate.children, "an OR")
          .map((child) => this.operand(child, predicate))
          .join(this.compact ? "|" : " or ");
      case "not":
        return this.negation(predicate);
      case "in":
      case "range":
      case "missing":
        return this.compact ? formatFilter(predicate) : this.condition(predicate);
      case "compare":
        return this.compare(predicate.left, predicate.relation, predicate.right);
      case "moved":
        return `moved(${householdTerm(predicate.first)}${this.comma}${householdTerm(predicate.second)})`;
      case "exists":
      case "every":
        return `${this.binder(predicate)}:${this.space}${this.predicate(predicate.body)}`;
    }
  }

  operand(child: Predicate, parent: And | Or | Not): string {
    const written = this.predicate(child);
    const grouped =
      child.kind === "exists" ||
      child.kind === "every" ||
      ((child.kind === "and" || child.kind === "or") &&
        (parent.kind === "not" || child.kind !== parent.kind));
    return grouped ? `(${written})` : written;
  }

  negation(predicate: Not): string {
    if (this.compact) return `!${this.operand(predicate.child, predicate)}`;
    const child = predicate.child;
    switch (child.kind) {
      case "in": {
        const reading = `${relativeKey(child.concept, child.of)}${waveSuffix(child.at)}`;
        return child.states.length === 1
          ? `${reading} != ${child.states[0]}`
          : `${reading} not in {${child.states.join(", ")}}`;
      }
      case "range":
        if (child.minimum === null && child.maximum !== null && child.upperInclusive)
          return `${relativeKey(child.concept, child.of)}${waveSuffix(child.at)} > ${formatNumber(child.maximum)}`;
        break;
      case "missing":
        return `${relativeKey(child.concept, child.of)}${waveSuffix(child.at)} is not missing${reasons(child.reasons)}`;
    }
    return `not ${this.operand(child, predicate)}`;
  }

  condition(condition: Filter): string {
    const reading = `${relativeKey(condition.concept, condition.of)}${waveSuffix(condition.at)}`;
    switch (condition.kind) {
      case "in":
        return condition.states.length === 1
          ? `${reading} = ${condition.states[0]}`
          : `${reading} in {${condition.states.join(", ")}}`;
      case "range": {
        const { minimum, maximum, upperInclusive } = condition;
        if (minimum !== null && maximum === null) return `${reading} >= ${formatNumber(minimum)}`;
        if (minimum === null && maximum !== null)
          return `${reading} ${upperInclusive ? "<=" : "<"} ${formatNumber(maximum)}`;
        return `${reading} in ${formatBounds(minimum, maximum, upperInclusive)}`;
      }
      case "missing":
        return `${reading} is missing${reasons(condition.reasons)}`;
    }
  }

  // A reading on the right of `=` or `!=` carries its wave, and a number right
  // of a reading is parenthesised where it would otherwise read as a state or
  // a level 1 condition, so the text parses back to a comparison.
  compare(left: Value, relation: Relation, right: Value): string {
    let written = this.value(right);
    if ((relation === "=" || relation === "!=") && right.kind === "reading" && right.at === "view")
      written += "@view";
    if (left.kind === "reading" && right.kind === "number") {
      const ordering = relation !== "=" && relation !== "!=";
      if (ordering || STATE.test(written)) written = `(${written})`;
    }
    return `${this.value(left)}${this.space}${relation}${this.space}${written}`;
  }

  value(value: Value): string {
    switch (value.kind) {
      case "reading":
        return `${relativeKey(value.concept, value.of)}${waveSuffix(value.at)}`;
      case "number":
        return formatNumber(value.value);
      case "arithmetic": {
        const precedence = PRECEDENCE[value.operator];
        let left = this.value(value.left);
        if (value.left.kind === "arithmetic" && PRECEDENCE[value.left.operator] < precedence)
          left = `(${left})`;
        let right = this.value(value.right);
        if (value.right.kind === "arithmetic" && PRECEDENCE[value.right.operator] <= precedence)
          right = `(${right})`;
        return `${left}${this.space}${value.operator}${this.space}${right}`;
      }
      case "call":
        return `${value.function}(${value.arguments.map((argument) => this.value(argument)).join(this.comma)})`;
      case "members":
        if (value.of !== null) return `${value.aggregate}(members${this.comma}${this.value(value.of)})`;
        if (value.where !== null)
          return `${value.aggregate}(members where ${this.predicate(value.where)})`;
        return `${value.aggregate}(members)`;
      case "overlap":
        return `resident_overlap(${household(value.first)}${this.comma}${household(value.second)})`;
    }
  }

  binder(quantifier: Exists | Every): string {
    const word = quantifier.variables.length === 1 ? "wave" : "waves";
    return `${quantifier.kind} ${word} ${this.binding(quantifier.variables, quantifier.constraints)}`;
  }

  binding(variables: string[], constraints: WaveOrder[]): string {
    return chains(variables, constraints)
      .map((chain) =>
        chain
          .map(([order, item], index) =>
            index === 0 ? term(item) : `${this.space}${order}${this.space}${term(item)}`,
          )
          .join(""),
      )
      .join(this.comma);
  }
}

function reasons(listed: string[]): string {
  return listed.length ? `(${listed.join(", ")})` : "";
}

// The binding as chains of [order, term], the first order empty: each
// constraint continues the chain whose last term is its left term, and a
// variable in no constraint is a chain of its own. Chains are ordered by the
// first variable they name, so the variables keep their binding order.
function chains(variables: string[], constraints: WaveOrder[]): [string, WaveTerm][][] {
  const found: [string, WaveTerm][][] = [];
  for (const constraint of constraints) {
    const chain = found[found.length - 1];
    if (chain && sameTerm(chain[chain.length - 1][1], constraint.left))
      chain.push([constraint.order, constraint.right]);
    else
      found.push([
        ["", constraint.left],
        [constraint.order, constraint.right],
      ]);
  }
  const named = new Set(
    found.flatMap((chain) => chain.flatMap(([, item]) => (typeof item === "object" ? [item.var] : []))),
  );
  for (const name of variables) if (!named.has(name)) found.push([["", { var: name }]]);
  const first = (chain: [string, WaveTerm][]): number => {
    const positions = chain.flatMap(([, item]) =>
      typeof item === "object" && variables.includes(item.var) ? [variables.indexOf(item.var)] : [],
    );
    return positions.length ? Math.min(...positions) : -1;
  };
  return found.sort((a, b) => first(a) - first(b));
}

function sameTerm(a: WaveTerm, b: WaveTerm): boolean {
  return typeof a === "object" && typeof b === "object" ? a.var === b.var : a === b;
}

function householdTerm(at: HouseholdWave): string {
  return typeof at === "object" ? at.var : String(at);
}

// `household@wave`, or `household` for the view wave (docs/design/phase6.md
// §2.2).
function household({ at }: HouseholdAt): string {
  return at === "view" ? "household" : `household@${householdTerm(at)}`;
}

function term(item: WaveTerm): string {
  return typeof item === "object" ? item.var : String(item);
}

function nonEmpty(children: Predicate[], what: string): Predicate[] {
  if (!children.length) throw new Error(`${what} needs at least one condition`);
  return children;
}
