import { afterEach, describe, expect, it, vi } from "vitest";
import ids from "../../../tests/fixtures/phase7/search_ids.json";
import text from "../../../tests/fixtures/phase7/search_text.json";
import { searchRequest, searchSchema } from "./api";
import { MatchClass, matchPage, pagesFor, pages } from "./pages";

describe("the /search payloads", () => {
  it("parse with the Zod schema", () => {
    const words = searchSchema.parse(text);
    expect(words.groups.map((group) => group.kind)).toEqual(["cohort", "view", "concept", "variable"]);
    expect(words.groups.find((group) => group.kind === "variable")?.more).toBe(true);
    const digits = searchSchema.parse(ids);
    expect(digits.groups.map((group) => group.kind)).toEqual(["person", "household"]);
    expect(digits.groups[0].items).toHaveLength(5);
  });

  it("reject a group of an unknown kind or an item of the wrong shape", () => {
    expect(() => searchSchema.parse({ q: "x", groups: [{ kind: "place", more: false, items: [] }] })).toThrow();
    expect(() =>
      searchSchema.parse({ q: "x", groups: [{ kind: "person", more: false, items: [{ pid: "1" }] }] }),
    ).toThrow();
  });
});

describe("searchRequest", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("asks the /api rewrite, with the kinds and limit it was given", async () => {
    const fetch = vi.fn(() => Promise.resolve(new Response(JSON.stringify(ids))));
    vi.stubGlobal("fetch", fetch);
    const controller = new AbortController();
    await searchRequest("4018", ["person", "household"], 50, controller.signal);
    await searchRequest("inc", null, 5);
    const calls = fetch.mock.calls as unknown as [string, RequestInit][];
    expect(calls[0][0]).toBe("/api/search?q=4018&kinds=person%2Chousehold&limit=50");
    expect(calls[0][1].signal).toBe(controller.signal);
    expect(calls[1][0]).toBe("/api/search?q=inc&limit=5");
  });
});

describe("matchPage", () => {
  const entry = (label: string, ...keywords: string[]) => ({ label, path: "/", keywords });

  it("classes a match as the backend does", () => {
    const saved = entry("Saved cohorts");
    expect(matchPage("saved cohorts", saved)).toBe(MatchClass.Exact);
    expect(matchPage("Sav", saved)).toBe(MatchClass.Prefix);
    expect(matchPage("coh sav", saved)).toBe(MatchClass.Words);
    expect(matchPage("hort", saved)).toBe(MatchClass.Substring);
    expect(matchPage("views", saved)).toBeNull();
  });

  it("takes the best class over the label and the keywords, ignoring case and spacing", () => {
    expect(matchPage("  DROP  out ", entry("Attrition", "drop out"))).toBe(MatchClass.Exact);
    expect(matchPage("attr", entry("Attrition", "dropout"))).toBe(MatchClass.Prefix);
  });

  it("needs two characters", () => {
    expect(matchPage("a", entry("Attrition"))).toBeNull();
  });
});

describe("pagesFor", () => {
  it("lists every page for an empty query", () => {
    expect(pagesFor("  ")).toEqual(pages);
    expect(pages.map((page) => page.label)).toEqual([
      "Overview",
      "Cohorts over time",
      "Attrition",
      "Data checks",
      "Variables",
      "Concepts",
      "Saved cohorts",
      "Saved views",
    ]);
  });

  it("ranks the better class first, then the listed order", () => {
    expect(pagesFor("coh").map((page) => page.label)).toEqual(["Cohorts over time", "Saved cohorts"]);
    expect(pagesFor("saved").map((page) => page.label)).toEqual(["Saved cohorts", "Saved views"]);
  });

  it("finds nothing for digits or for text no page names", () => {
    expect(pagesFor("4018")).toEqual([]);
    expect(pagesFor("zzzz")).toEqual([]);
  });
});
