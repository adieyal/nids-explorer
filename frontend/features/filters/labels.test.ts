import { describe, expect, it } from "vitest";
import { parseFilter, parseFilters, parseRule } from "@/features/language";
import { expressionLabel, filterLabel, type FilterConcept } from "./labels";

const employment: FilterConcept = {
  key: "employment_status",
  title: "Employment status",
  entity: "person",
  kind: "category",
  unit: "",
  states: [
    { key: "employed", label: "Employed" },
    { key: "unemployed", label: "Unemployed" },
  ],
};
const age: FilterConcept = { key: "age", title: "Age", entity: "person", kind: "number", unit: "years", states: [] };
const lookup = (key: string) => [employment, age].find((concept) => concept.key === key);
const labelOf = (text: string) => {
  const predicate = parseFilters([text]);
  if (!predicate) throw new Error("empty");
  return expressionLabel(predicate, lookup);
};

describe("filter chip labels", () => {
  it("name a relative's value: Mother's employment status", () => {
    expect(labelOf("mother.employment_status:employed@2")).toBe(
      "Mother's employment status: Employed (W2)",
    );
    expect(labelOf("father.age:13..19")).toBe("Father's age 13–19");
    expect(labelOf("partner.employment_status:missing(no_relative)")).toBe(
      "Partner's employment status missing (no linked relative)",
    );
  });

  it("keep a person's own condition as it was, with the wave in brackets", () => {
    expect(labelOf("employment_status:unemployed@3")).toBe("Employment status: Unemployed (W3)");
    expect(labelOf("age:13..19")).toBe("Age 13–19");
  });

  it("read @first, @last and @previous as the first, last and previous wave", () => {
    expect(labelOf("age:13..19@first")).toBe("Age 13–19 (first wave)");
    expect(labelOf("employment_status:employed@last")).toBe("Employment status: Employed (last wave)");
    expect(labelOf("employment_status:employed@previous")).toBe("Employment status: Employed (previous wave)");
  });

  it("keep an acronym's capitals after the relative", () => {
    const hiv = { ...age, key: "hiv", title: "HIV status" };
    expect(filterLabel(parseFilter("mother.hiv:1..5"), hiv)).toBe("Mother's HIV status 1–5");
  });

  it("read moved and resident_overlap as their rule text", () => {
    const moved = parseRule("moved(1, 2)");
    expect(expressionLabel(moved.predicate, lookup)).toBe("moved(1, 2)");
    const overlap = parseRule("resident_overlap(household@1, household@2) < 0.5");
    expect(expressionLabel(overlap.predicate, lookup)).toBe(
      "resident_overlap(household@1, household@2) < 0.5",
    );
  });

  it("label one condition directly", () => {
    expect(filterLabel(parseFilter("mother.age:13..19"), age)).toBe("Mother's age 13–19");
  });
});
