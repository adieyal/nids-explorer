import { describe, expect, it } from "vitest";
import cases from "../../../tests/fixtures/filter_syntax_cases.json";
import {
  conditionsOf,
  formatLiterals,
  literalsOf,
  NOT_NOTE,
  predicateLabel,
  textsFromExpression,
} from "./compound";
import { filterTexts, withFilters } from "./params";
import { formatFilter, parseExpression } from "@/features/language";

// What a chip holds after its texts go through the URL and back.
const throughUrl = (texts: string[]) =>
  filterTexts(
    new URLSearchParams(withFilters(new URLSearchParams("wave=2"), texts).toString()),
  );

describe("compound chips round-trip through the URL", () => {
  it.each(cases.compound)("$text", ({ text, canonical }) => {
    // Edit as text: the expression becomes its canonical chips.
    const texts = textsFromExpression(text);
    expect(texts).toEqual(canonical);
    expect(throughUrl(texts)).toEqual(canonical);
    // An OR of literals is rebuilt exactly by the chip controls.
    for (const chip of throughUrl(texts)) {
      const literals = literalsOf(parseExpression(chip));
      if (literals) expect(formatLiterals(literals)).toBe(chip);
    }
  });
});

describe("chip shapes", () => {
  const editable = (text: string) => literalsOf(parseExpression(text)) !== null;
  it("edits ORs of conditions and negated conditions with the chip controls", () => {
    expect(editable("employment_status:employed|age:..<18")).toBe(true);
    expect(editable("!marital_status:married@1")).toBe(true);
    expect(editable("!gender:female|race:african")).toBe(true);
  });
  it("edits nested and negated groups as text", () => {
    expect(editable("(gender:female;age:13..19)|employment_status:employed")).toBe(false);
    expect(editable("!(gender:female|gender:male)")).toBe(false);
    expect(editable("!!gender:female")).toBe(false);
  });
  it("toggles not and adds an alternative", () => {
    const [first] = literalsOf(parseExpression("gender:female")) ?? [];
    const second = literalsOf(parseExpression("age:..17"))?.[0];
    expect(
      formatLiterals([{ ...first, negated: true }, second!]),
    ).toBe("!gender:female|age:..17");
  });
});

describe("chip labels", () => {
  const label = (text: string) =>
    predicateLabel(parseExpression(text), (condition) => formatFilter(condition));
  it("says that a negated comparison excludes people with no record", () => {
    expect(label("!marital_status:married")).toBe(
      `not marital_status:married (${NOT_NOTE})`,
    );
    expect(label("!(gender:female|age:13..19)")).toBe(
      `not (gender:female or age:13..19) (${NOT_NOTE})`,
    );
  });
  it("adds no note to a negated missing condition, which is never unknown", () => {
    expect(label("!household_income:missing@2")).toBe(
      "not household_income:missing@2",
    );
  });
  it("parenthesises groups as the syntax does", () => {
    expect(label("(gender:female;age:13..19)|employment_status:employed")).toBe(
      "(gender:female and age:13..19) or employment_status:employed",
    );
  });
  it("lists every condition", () => {
    expect(
      conditionsOf(parseExpression("!(gender:female|age:13..19);race:african")).map(
        (condition) => condition.concept,
      ),
    ).toEqual(["gender", "age", "race"]);
  });
});
