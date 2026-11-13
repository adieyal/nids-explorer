import { describe, expect, it } from "vitest";
import cases from "../../../tests/fixtures/chart_syntax_cases.json";
import {
  chartTexts,
  dataText,
  type Basis,
  DEFAULT_CHARTS,
  formatChart,
  parseChart,
  withCharts,
} from "./params";

// The cases shared with the Python codec (tests/test_views_charts_shared.py).
describe("shared chart cases", () => {
  it.each(cases.valid)(
    "reads and writes $text",
    ({ text, concept, by, waves, pct }) => {
      const spec = { concept, by, waves, pct: pct as Basis | null };
      expect(parseChart(text)).toEqual(spec);
      expect(formatChart(spec)).toBe(text);
    },
  );
  it.each(cases.invalid)("rejects %j", (text) => {
    expect(parseChart(text)).toBeNull();
  });
});

describe("chart parameters", () => {
  it("reads a concept and an optional split", () => {
    expect(parseChart("age")).toEqual({
      concept: "age",
      by: null,
      waves: false,
      pct: null,
    });
    expect(parseChart("employment_status:by=gender")).toEqual({
      concept: "employment_status",
      by: "gender",
      waves: false,
      pct: null,
    });
  });
  it("rejects other forms", () => {
    for (const text of ["", ":by=gender", "age:by=", "age:gender", "a:by=b:by=c"])
      expect(parseChart(text)).toBeNull();
  });
  it("formats what it reads", () => {
    for (const text of ["age", "employment_status:by=gender"]) {
      const spec = parseChart(text);
      expect(spec && formatChart(spec)).toBe(text);
    }
  });
  it("shares data between charts that differ only in their basis", () => {
    const spec = parseChart("employment_status:by=gender:pct=col");
    expect(spec && dataText(spec)).toBe("employment_status:by=gender");
  });
  it("shows the defaults until the URL lists charts, and none for an empty c=", () => {
    expect(chartTexts(new URLSearchParams("wave=2"))).toEqual(DEFAULT_CHARTS);
    expect(chartTexts(new URLSearchParams("c=age&c=gender:by=race"))).toEqual([
      "age",
      "gender:by=race",
    ]);
    expect(chartTexts(new URLSearchParams("c="))).toEqual([]);
  });
  it("writes the full list and keeps every other parameter", () => {
    const search = new URLSearchParams("wave=2&f=age:20..30&sort=age&page=3&c=age");
    expect(withCharts(search, ["age", "gender"]).toString()).toBe(
      "wave=2&f=age%3A20..30&sort=age&page=3&c=age&c=gender",
    );
    expect(withCharts(search, []).getAll("c")).toEqual([""]);
  });
});
