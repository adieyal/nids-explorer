import { describe, expect, it } from "vitest";
import {
  chartTexts,
  DEFAULT_CHARTS,
  formatChart,
  parseChart,
  withCharts,
} from "./params";

describe("chart parameters", () => {
  it("reads a concept and an optional split", () => {
    expect(parseChart("age")).toEqual({ concept: "age", by: null });
    expect(parseChart("employment_status:by=gender")).toEqual({
      concept: "employment_status",
      by: "gender",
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
