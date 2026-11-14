import { describe, expect, it } from "vitest";
import filterCases from "../../../tests/fixtures/filter_syntax_cases.json";
import ruleCases from "../../../tests/fixtures/rule_language_cases.json";
import {
  FilterSyntaxError,
  RuleSyntaxError,
  codePointOffset,
  expectedAt,
  formatCompact,
  formatDefinition,
  formatExpression,
  formatFilter,
  formatFilters,
  formatReadable,
  parseDefinition,
  parseExpression,
  parseFilter,
  parseFilters,
  parseRule,
  utf16Offset,
  type And,
  type Definition,
  type Predicate,
  type Value,
} from ".";

// The same cases run through explorer/modules/language in
// tests/test_rules_syntax_shared.py (filter_syntax_cases.json) and
// tests/test_language_syntax_shared.py (rule_language_cases.json), which is
// the reference.

// JSON has no -0, so compare structures as JSON values.
const asJson = (value: unknown): unknown => JSON.parse(JSON.stringify(value));

function syntaxError<E extends RuleSyntaxError>(
  parse: () => unknown,
  kind: new (...args: never[]) => E,
): E {
  try {
    parse();
  } catch (caught) {
    if (caught instanceof kind) return caught;
    throw caught;
  }
  throw new Error(`expected a ${kind.name}`);
}

const filterError = (parse: () => unknown) => syntaxError(parse, FilterSyntaxError);

function canonical(texts: readonly string[]): string[] {
  const parsed = parseFilters(texts);
  if (parsed === null) throw new Error("expected filters");
  return formatFilters(parsed);
}

describe("valid filters", () => {
  it.each(filterCases.valid)("parses $text", ({ text, filter }) => {
    expect(asJson(parseFilter(text))).toEqual(filter);
    expect(asJson(parseExpression(text))).toEqual(filter);
  });
  it.each(filterCases.valid)("formats $text canonically", ({ text, canonical: written }) => {
    expect(formatFilter(parseFilter(text))).toBe(written);
    expect(canonical([text])).toEqual([written]);
  });
  it.each(filterCases.valid)("keeps $canonical stable", ({ canonical: written }) => {
    expect(formatFilter(parseFilter(written))).toBe(written);
  });
});

describe("invalid filters", () => {
  it.each(filterCases.invalid)("rejects '$text'", ({ text, fragment }) => {
    const error = filterError(() => parseFilters([text]));
    expect(error.text).toBe(text);
    expect(error.fragment).toBe(fragment);
  });
  it.each(filterCases.invalid_rule_parser)(
    "rejects '$text' where whitespace ends the atom",
    ({ text, fragment }) => {
      expect(filterError(() => parseFilters([text])).fragment).toBe(fragment);
    },
  );
});

describe("compound expressions", () => {
  it.each(filterCases.compound)("parses $text", ({ text, predicate }) => {
    expect(asJson(parseExpression(text))).toEqual(predicate);
  });
  it.each(filterCases.compound)("formats $text canonically", ({ text, canonical: written }) => {
    expect(canonical([text])).toEqual(written);
  });
  it.each(filterCases.compound)(
    "keeps the canonical form of $text stable",
    ({ canonical: written }) => {
      expect(canonical(written)).toEqual(written);
    },
  );
  it.each(filterCases.compound_invalid)("rejects '$text'", ({ text, fragment }) => {
    const error = filterError(() => parseFilters([text]));
    expect(error.text).toBe(text);
    expect(error.fragment).toBe(fragment);
  });
});

describe("normalisation and canonical writing", () => {
  const a: Predicate = { kind: "in", concept: "a", states: ["a"], at: "view" };
  const b: Predicate = { kind: "in", concept: "b", states: ["a"], at: "view" };
  const c: Predicate = { kind: "in", concept: "c", states: ["a"], at: "view" };

  it("splices top-level ANDs across filters", () => {
    expect(parseFilters(["a:a;b:a", "(c:a)"])).toEqual({ kind: "and", children: [a, b, c] });
    expect(parseFilters([])).toBeNull();
  });

  it("splices nested ANDs into one filter per child", () => {
    expect(
      formatFilters({
        kind: "and",
        children: [a, { kind: "and", children: [b, { kind: "and", children: [c] }] }],
      }),
    ).toEqual(["a:a", "b:a", "c:a"]);
  });

  it("parenthesises compounds of the other kind and under not", () => {
    expect(
      formatExpression({
        kind: "not",
        child: {
          kind: "or",
          children: [
            { kind: "not", child: a },
            { kind: "and", children: [b, c] },
          ],
        },
      }),
    ).toBe("!(!a:a|(b:a;c:a))");
  });

  it("refuses to write an empty compound", () => {
    expect(() => formatExpression({ kind: "or", children: [] })).toThrow();
    expect(() =>
      formatFilters({
        kind: "and",
        children: [{ kind: "not", child: { kind: "and", children: [] } }],
      }),
    ).toThrow();
  });

  it("names the whole value in a condition error inside an expression", () => {
    const error = filterError(() => parseExpression("a:a|age:13..19@X"));
    expect(error.text).toBe("a:a|age:13..19@X");
    expect(error.fragment).toBe("X");
    expect(error.message).toBe("filter 'a:a|age:13..19@X': 'X' is not a wave number");
  });

  it("refuses a wave variable no quantifier binds", () => {
    expect(filterError(() => parseExpression("a:a|age:13..19@x")).fragment).toBe("x");
    expect(filterError(() => parseFilter("age:13..19@x")).reason).toBe(
      "wave variable 'x' is not bound by exists or every",
    );
  });

  it("names the stray text after a closed group", () => {
    expect(filterError(() => parseExpression("(a:a)b:a;c:a")).fragment).toBe("b:a");
    expect(filterError(() => parseExpression("gender:a(b")).fragment).toBe("(");
    expect(filterError(() => parseExpression("(")).fragment).toBe("(");
    expect(filterError(() => parseExpression(")")).fragment).toBe(")");
  });
});

describe("nesting limit", () => {
  it.each(Array.from({ length: 17 }, (_, depth) => depth))(
    "accepts groups and negations %i deep",
    (depth) => {
      const groups = depth - Math.floor(depth / 2);
      const text = `${"!".repeat(Math.floor(depth / 2))}${"(".repeat(groups)}a:a${")".repeat(groups)}`;
      expect(parseExpression(text)).toBeTruthy();
    },
  );
  it.each([
    [`${"(".repeat(17)}a:a${")".repeat(17)}`, "("],
    [`${"!".repeat(17)}a:a`, "!"],
    [`${"!".repeat(16)}(a:a)`, "("],
  ])("rejects '%s'", (text, fragment) => {
    expect(filterError(() => parseExpression(text)).fragment).toBe(fragment);
  });
});

function compactTexts(predicate: Predicate): string[] {
  return predicate.kind === "and" ? formatFilters(predicate) : [formatCompact(predicate)];
}

describe("rule expressions", () => {
  it.each(ruleCases.expressions)("parses $text to its document", ({ text, predicate }) => {
    expect(asJson(parseRule(text).predicate)).toEqual(predicate);
  });
  it.each(ruleCases.expressions)(
    "formats $text to both canonical texts",
    ({ text, compact, readable }) => {
      const { predicate } = parseRule(text);
      expect(compactTexts(predicate)).toEqual(compact);
      expect(formatReadable(predicate)).toBe(readable);
    },
  );
  it.each(ruleCases.expressions)(
    "parses both canonical texts of $text back to the tree",
    ({ text, compact, readable }) => {
      const { predicate } = parseRule(text);
      expect(parseRule(readable).predicate).toEqual(predicate);
      expect(parseRule(formatCompact(predicate)).predicate).toEqual(predicate);
      const expected: And =
        predicate.kind === "and" ? predicate : { kind: "and", children: [predicate] };
      expect(parseFilters(compact)).toEqual(expected);
    },
  );
  it.each(ruleCases.expressions)("gives every span of $text a node", ({ text }) => {
    const { predicate, spans } = parseRule(text);
    expect(spans.get("")).toEqual({ start: text.length - text.trimStart().length, end: text.trimEnd().length });
    for (const [path, span] of spans) {
      expect(nodeAt(predicate, path), path).toBeDefined();
      expect(span.start).toBeLessThan(span.end);
    }
  });
});

// The node at a span path: child indices joined with ".".
function nodeAt(root: Predicate | Value, path: string): Predicate | Value | undefined {
  let item: Predicate | Value | null | undefined = root;
  for (const step of path ? path.split(".").map(Number) : []) {
    if (!item) return undefined;
    switch (item.kind) {
      case "and":
      case "or":
        item = item.children[step];
        break;
      case "not":
        item = step === 0 ? item.child : undefined;
        break;
      case "exists":
      case "every":
        item = step === 0 ? item.body : undefined;
        break;
      case "compare":
      case "arithmetic":
        item = [item.left, item.right][step];
        break;
      case "call":
        item = item.arguments[step];
        break;
      case "members":
        item = step === 0 ? (item.where ?? item.of) : undefined;
        break;
      default:
        return undefined;
    }
  }
  return item ?? undefined;
}

describe("definitions", () => {
  it.each(ruleCases.definitions)("parses $text to its document", ({ text, definition }) => {
    expect(asJson(parseDefinition(text).definition)).toEqual(definition);
  });
  it.each(ruleCases.definitions)(
    "formats $text readably and parses it back",
    ({ text, readable }) => {
      const { definition } = parseDefinition(text);
      expect(formatDefinition(definition)).toBe(readable);
      expect(parseDefinition(readable).definition).toEqual(definition satisfies Definition);
    },
  );
});

describe("invalid rules", () => {
  it.each(ruleCases.invalid as { text: string; start: number; end: number; message: string; mode?: string }[])(
    "rejects $text",
    ({ text, start, end, message, mode }) => {
      const error = syntaxError(
        () => (mode === "definition" ? parseDefinition(text) : parseRule(text)),
        RuleSyntaxError,
      );
      // The fixture gives code point offsets, as Python reports them.
      expect([
        codePointOffset(text, error.start),
        codePointOffset(text, error.end),
        error.reason,
      ]).toEqual([start, end, message]);
    },
  );
});

describe("completions", () => {
  it.each(ruleCases.completions as { text: string; cursor: number; mode?: "rule" | "definition"; expect: unknown }[])(
    "expects at $cursor in '$text'",
    ({ text, cursor, mode, expect: expected }) => {
      expect(expectedAt(text, utf16Offset(text, cursor), mode)).toEqual(expected);
    },
  );
});

describe("relational syntax (docs/design/phase6.md §2.2)", () => {
  it("splits a relative prefix from the concept key", () => {
    const expected: Predicate = { kind: "in", concept: "adult.a_marstt", states: ["1"], at: 2, of: "mother" };
    expect(parseRule("mother.adult.a_marstt:1@2").predicate).toEqual(expected);
    expect(parseRule("mother.adult.a_marstt@2 = 1").predicate).toEqual(expected);
    expect(formatReadable(expected)).toBe("mother.adult.a_marstt@2 = 1");
    expect(formatCompact(expected)).toBe("mother.adult.a_marstt:1@2");
  });

  it("reserves the new words", () => {
    for (const word of ["mother", "father", "partner", "moved", "resident_overlap", "household", "previous"]) {
      const error = syntaxError(() => parseRule(`age > 3 and ${word} = 3`), RuleSyntaxError);
      expect(error.reason).toBe(`'${word}' is a reserved word`);
      expect(() => parseRule(`exists wave ${word}: age@${word} > 3`)).toThrow(RuleSyntaxError);
    }
  });

  it("parses previous and household waves", () => {
    expect(parseRule("marital_status:married@previous").predicate).toEqual({
      kind: "in",
      concept: "marital_status",
      states: ["married"],
      at: "previous",
    });
    const { definition } = parseDefinition("resident_overlap(household@previous, household) < 0.5");
    expect(definition.kind === "flag" && formatCompact(definition.predicate)).toBe(
      "resident_overlap(household@previous,household)<0.5",
    );
    expect(parseRule("moved(1, view) in every wave").predicate).toEqual({
      kind: "every",
      variables: ["w"],
      constraints: [],
      body: { kind: "moved", first: 1, second: { var: "w" } },
    });
  });

  it.each([
    ["moved(1, first)", 9, 14, "'first' is a reserved word, not a wave variable"],
    ["moved(1, 2.5)", 9, 12, "expected a wave, found '2.5'"],
    ["resident_overlap(household)", 0, 27, "resident_overlap needs two households: resident_overlap(household@a, household@b)"],
    ["resident_overlap(household@last, household)", 27, 31, "'last' is not a household wave"],
  ] as const)("rejects %s as Python does", (text, start, end, message) => {
    const error = syntaxError(() => parseRule(text), RuleSyntaxError);
    expect([error.start, error.end, error.reason]).toEqual([start, end, message]);
  });
});

describe("offsets", () => {
  const text = 'bins age: a "é😀" = ..1 b = 1..';

  it("converts UTF-16 offsets to code points and back", () => {
    const emoji = text.indexOf("😀");
    expect(codePointOffset(text, emoji)).toBe(emoji);
    expect(codePointOffset(text, emoji + 2)).toBe(emoji + 1);
    expect(codePointOffset(text, text.length)).toBe(text.length - 1);
    for (let point = 0; point < [...text].length; point += 1)
      expect(codePointOffset(text, utf16Offset(text, point))).toBe(point);
  });

  it("counts a label's length in code points", () => {
    expect(() => parseDefinition(`bins age: a "${"😀".repeat(80)}" = ..1`)).not.toThrow();
  });
});
