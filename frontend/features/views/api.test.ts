import { describe, expect, it } from "vitest";
import { applyView, describeView, modified, viewParams, type SavedView } from "./api";

const view: SavedView = {
  id: "v1",
  name: "Income lens",
  page: "overview",
  params: [
    ["wave", "2"],
    ["c", "household_income"],
    ["c", "gender:by=employment_status"],
  ],
  issues: [],
  updated: "2026-11-13T20:00:00+00:00",
};

describe("applying a view", () => {
  it("keeps the scope and filters, replaces the view keys and labels the view", () => {
    const search = new URLSearchParams(
      "cohort=a&vs=b&f=age:20..30&wave=4&c=gender&page=3&view=old",
    );
    expect(applyView(view, search).toString()).toBe(
      "cohort=a&vs=b&f=age%3A20..30&wave=2&c=household_income&c=gender%3Aby%3Demployment_status&view=v1",
    );
  });

  it("is unmodified until the wave or the charts change", () => {
    const applied = applyView(view, new URLSearchParams("cohort=a"));
    expect(modified(view, applied)).toBe(false);
    const wave = new URLSearchParams(applied);
    wave.set("wave", "3");
    expect(modified(view, wave)).toBe(true);
    const charts = new URLSearchParams(applied);
    charts.append("c", "age");
    expect(modified(view, charts)).toBe(true);
    // Filters and scope are not part of a view.
    const filtered = new URLSearchParams(applied);
    filtered.append("f", "gender:female");
    filtered.set("cohort", "other");
    expect(modified(view, filtered)).toBe(false);
  });

  it("reads the URL's view keys in order", () => {
    expect(viewParams(new URLSearchParams("c=a&cohort=x&wave=1&c="))).toEqual([
      ["c", "a"],
      ["wave", "1"],
      ["c", ""],
    ]);
  });

  it("describes what a view holds", () => {
    expect(describeView(view)).toBe("Wave 2 · 2 charts");
    expect(describeView({ ...view, params: [["c", ""]] })).toBe("0 charts");
  });
});
