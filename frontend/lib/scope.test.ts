import { describe, expect, it } from "vitest";
import { readScope, withScope, scopeQuery } from "./scope";

describe("readScope", () => {
  it("reads cohort and vs from URLSearchParams", () => {
    expect(readScope(new URLSearchParams("cohort=a1&vs=b2&wave=2"))).toEqual({
      cohort: "a1",
      vs: "b2",
    });
  });

  it("reads route searchParams, taking the first of repeated values", () => {
    expect(readScope({ cohort: ["a1", "x"], vs: undefined })).toEqual({
      cohort: "a1",
      vs: null,
    });
  });

  it("treats an absent or empty value as none (the entire dataset)", () => {
    expect(readScope(new URLSearchParams("cohort=&f=age:13..19"))).toEqual({
      cohort: null,
      vs: null,
    });
  });
});

describe("withScope", () => {
  it("sets both parameters and keeps everything else", () => {
    const query = withScope(new URLSearchParams("wave=2&f=gender:female"), {
      cohort: "a1",
      vs: "b2",
    });
    expect(query.toString()).toBe("wave=2&f=gender%3Afemale&cohort=a1&vs=b2");
  });

  it("removes a parameter the scope does not hold, without touching its input", () => {
    const input = new URLSearchParams("cohort=a1&vs=b2&wave=3");
    expect(withScope(input, { cohort: "c3", vs: null }).toString()).toBe(
      "cohort=c3&wave=3",
    );
    expect(input.toString()).toBe("cohort=a1&vs=b2&wave=3");
  });
});

describe("scopeQuery", () => {
  it("keeps only the scope", () => {
    expect(scopeQuery(new URLSearchParams("wave=2&vs=b&cohort=a&f=x")).toString()).toBe(
      "cohort=a&vs=b",
    );
    expect(scopeQuery({ wave: "2", cohort: "" }).toString()).toBe("");
  });
});
