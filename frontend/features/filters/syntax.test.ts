import { describe, expect, it } from "vitest";
import cases from "../../../tests/fixtures/filter_syntax_cases.json";
import { FilterSyntaxError, formatFilter, parseFilter } from "./syntax";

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
