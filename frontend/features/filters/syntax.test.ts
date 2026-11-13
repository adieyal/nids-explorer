import { describe, expect, it } from "vitest";
import cases from "../../../tests/fixtures/filter_syntax_cases.json";
import {
  FilterSyntaxError,
  formatExpression,
  formatFilter,
  formatFilters,
  parseExpression,
  parseFilter,
  parseFilters,
  type Predicate,
} from "./syntax";

// The same cases run through explorer/modules/rules/domain/syntax.py in
// tests/test_rules_syntax_shared.py.

// JSON has no -0, so compare structures as JSON values.
const asJson = (value: unknown): unknown => JSON.parse(JSON.stringify(value));

describe("valid filters", () => {
  it.each(cases.valid)("parses $text", ({ text, filter }) => {
    expect(asJson(parseFilter(text))).toEqual(filter);
  });
  it.each(cases.valid)("formats $text canonically", ({ text, canonical }) => {
    expect(formatFilter(parseFilter(text))).toBe(canonical);
  });
  it.each(cases.valid)("keeps $canonical stable", ({ canonical }) => {
    expect(formatFilter(parseFilter(canonical))).toBe(canonical);
  });
});

describe("invalid filters", () => {
  it.each(cases.invalid)("rejects '$text'", ({ text, fragment }) => {
    let error: unknown;
    try {
      parseFilter(text);
    } catch (caught) {
      error = caught;
    }
    expect(error).toBeInstanceOf(FilterSyntaxError);
    expect((error as FilterSyntaxError).fragment).toBe(fragment);
  });
});

function syntaxError(parse: () => unknown): FilterSyntaxError {
  try {
    parse();
  } catch (caught) {
    if (caught instanceof FilterSyntaxError) return caught;
    throw caught;
  }
  throw new Error("expected a FilterSyntaxError");
}

function canonical(texts: readonly string[]): string[] {
  const parsed = parseFilters(texts);
  if (parsed === null) throw new Error("expected filters");
  return formatFilters(parsed);
}

describe("existing filters as expressions", () => {
  it.each(cases.valid)("parses $text unchanged", ({ text, filter }) => {
    expect(asJson(parseExpression(text))).toEqual(filter);
    expect(canonical([text])).toEqual([formatFilter(parseFilter(text))]);
  });
  it.each(cases.invalid)("still rejects '$text'", ({ text, fragment }) => {
    const error = syntaxError(() => parseFilters([text]));
    expect(error.text).toBe(text);
    expect(error.fragment).toBe(fragment);
  });
});

describe("compound expressions", () => {
  it.each(cases.compound)("parses $text", ({ text, predicate }) => {
    expect(asJson(parseExpression(text))).toEqual(predicate);
  });
  it.each(cases.compound)(
    "formats $text canonically",
    ({ text, canonical: written }) => {
      expect(canonical([text])).toEqual(written);
    },
  );
  it.each(cases.compound)(
    "keeps the canonical form of $text stable",
    ({ canonical: written }) => {
      expect(canonical(written)).toEqual(written);
    },
  );
});

describe("invalid compound expressions", () => {
  it.each(cases.compound_invalid)("rejects '$text'", ({ text, fragment }) => {
    const error = syntaxError(() => parseFilters([text]));
    expect(error.text).toBe(text);
    expect(error.fragment).toBe(fragment);
  });
});

describe("normalisation and canonical writing", () => {
  const a: Predicate = { kind: "in", concept: "a", states: ["a"], at: "view" };
  const b: Predicate = { kind: "in", concept: "b", states: ["a"], at: "view" };
  const c: Predicate = { kind: "in", concept: "c", states: ["a"], at: "view" };

  it("splices top-level ANDs across filters", () => {
    expect(parseFilters(["a:a;b:a", "(c:a)"])).toEqual({
      kind: "and",
      children: [a, b, c],
    });
    expect(parseFilters([])).toBeNull();
  });

  it("splices nested ANDs into one filter per child", () => {
    expect(
      formatFilters({
        kind: "and",
        children: [
          a,
          { kind: "and", children: [b, { kind: "and", children: [c] }] },
        ],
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
    const error = syntaxError(() => parseExpression("a:a|age:13..19@x"));
    expect(error.text).toBe("a:a|age:13..19@x");
    expect(error.fragment).toBe("x");
    expect(error.message).toBe(
      "filter 'a:a|age:13..19@x': 'x' is not a wave number",
    );
  });

  it("names the stray text after a closed group", () => {
    expect(syntaxError(() => parseExpression("(a:a)b:a;c:a")).fragment).toBe(
      "b:a",
    );
    expect(syntaxError(() => parseExpression("gender:a(b")).fragment).toBe("(");
    expect(syntaxError(() => parseExpression("(")).fragment).toBe("(");
    expect(syntaxError(() => parseExpression(")")).fragment).toBe(")");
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
    expect(syntaxError(() => parseExpression(text)).fragment).toBe(fragment);
  });
});
