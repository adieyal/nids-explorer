// The rule language's trees, as their JSON documents (docs/design/phase5.md
// §2.1, §2.5 and §5.4; docs/design/phase6.md §2.1 and §2.7; docs/adr/0008). explorer/modules/language/domain/tree.py
// and definitions.py are the Python side; the shared fixture
// tests/fixtures/rule_language_cases.json pins the shapes.

// A wave variable bound by `exists` or `every`.
export type WaveVar = { var: string };
// Where a reading is taken: the viewed wave, a fixed wave number, a wave
// variable, the first or last wave in which the concept is observed, or the
// wave before the one being read (concept definitions only).
export type WaveRef = "view" | number | WaveVar | "first" | "last" | "previous";
// A term of a quantifier's binding.
export type WaveTerm = "view" | number | WaveVar;
// Where a household is taken.
export type HouseholdWave = "view" | number | WaveVar | "previous";
// Whose value a relative reading takes; absent reads the person's own. A
// document writes `of` last and only when set.
export type Relative = "mother" | "father" | "partner";
// `->` is the next survey wave: right = left + 1.
export type Order = "<" | "<=" | "->";
export type WaveOrder = { left: WaveTerm; order: Order; right: WaveTerm };

export type InStates = {
  kind: "in";
  concept: string;
  states: string[];
  at: WaveRef;
  of?: Relative;
};
// The lower bound is inclusive; `null` is an open bound.
export type InRange = {
  kind: "range";
  concept: string;
  minimum: number | null;
  maximum: number | null;
  upperInclusive: boolean;
  at: WaveRef;
  of?: Relative;
};
// No reasons means missing for any reason.
export type IsMissing = {
  kind: "missing";
  concept: string;
  reasons: string[];
  at: WaveRef;
  of?: Relative;
};
export type Relation = "=" | "!=" | "<" | "<=" | ">" | ">=";
export type Compare = {
  kind: "compare";
  left: Value;
  relation: Relation;
  right: Value;
};
// The person's resident household at `second` is not the continuation of the
// one at `first`.
export type Moved = { kind: "moved"; first: HouseholdWave; second: HouseholdWave };
export type Condition = InStates | InRange | IsMissing | Compare | Moved;
// A compact condition atom (`concept:expr@wave`), phase 4's filter condition.
export type Filter = InStates | InRange | IsMissing;
export type And = { kind: "and"; children: Predicate[] };
export type Or = { kind: "or"; children: Predicate[] };
export type Not = { kind: "not"; child: Predicate };
// `variables` in binding order; `constraints` every adjacent pair of each chain.
export type Exists = {
  kind: "exists";
  variables: string[];
  constraints: WaveOrder[];
  body: Predicate;
};
export type Every = {
  kind: "every";
  variables: string[];
  constraints: WaveOrder[];
  body: Predicate;
};
export type Predicate = And | Or | Not | Condition | Exists | Every;

export type Reading = { kind: "reading"; concept: string; at: WaveRef; of?: Relative };
export type NumberValue = { kind: "number"; value: number };
export type Operator = "+" | "-" | "*" | "/";
export type Arithmetic = {
  kind: "arithmetic";
  operator: Operator;
  left: Value;
  right: Value;
};
export type FunctionName = "min" | "max" | "abs" | "round";
// round: (value, digits as a whole number).
export type Call = { kind: "call"; function: FunctionName; arguments: Value[] };
export type Aggregate = "count" | "sum" | "mean" | "min" | "max";
// An aggregate over the household's resident members; `where` for count only,
// `of` for the others. Derived concepts only (§5).
export type Members = {
  kind: "members";
  aggregate: Aggregate;
  where: Predicate | null;
  of: Value | null;
};
export type HouseholdAt = { at: HouseholdWave };
// Share of `first`'s residents who are residents of `second`.
export type Overlap = { kind: "overlap"; first: HouseholdAt; second: HouseholdAt };
export type Value = Reading | NumberValue | Arithmetic | Call | Members | Overlap;

export type Formula = { kind: "formula"; expression: Value };
export type Flag = { kind: "flag"; predicate: Predicate };
export type Group = { key: string; label: string | null; states: string[] };
export type Recode = {
  kind: "recode";
  concept: string;
  groups: Group[];
  drop: string[];
};
export type Bin = {
  key: string;
  label: string | null;
  minimum: number | null;
  maximum: number | null;
  upperInclusive: boolean;
};
export type Bins = { kind: "bins"; concept: string; bins: Bin[] };
export type Definition = Formula | Flag | Recode | Bins;

// Offsets in UTF-16 code units (JavaScript string indices); `end` is exclusive.
export type Span = { start: number; end: number };

// What may be written at a cursor (§9.1): the editor replaces `replace` with
// one of the options.
export type ExpectedOption =
  | { kind: "concept" }
  // A relative prefix (`mother.`, `father.`, `partner.`) before a concept key
  // (docs/design/phase6.md §12.4).
  | { kind: "relative" }
  | { kind: "state"; concept: string }
  | { kind: "reason" }
  | { kind: "wave" }
  | { kind: "variable"; names: string[] }
  | { kind: "keyword"; words: string[] }
  | { kind: "function"; names: string[] };
export type Expectation = { replace: Span; options: ExpectedOption[] };
