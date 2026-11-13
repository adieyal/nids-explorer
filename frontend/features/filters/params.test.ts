import { describe, expect, it } from "vitest";
import { addFilterQuery, selectionQuery, withoutAdd } from "./params";

describe("add= parameter", () => {
  it("asks the overview to open a filter and leaves the rest of the URL alone", () => {
    const query = addFilterQuery("adult.a_marstt");
    expect(query.toString()).toBe("add=adult.a_marstt");
    const search = new URLSearchParams("wave=2&f=age:13..19&add=adult.a_marstt");
    expect(withoutAdd(search).toString()).toBe("wave=2&f=age%3A13..19");
    expect(search.has("add")).toBe(true);
  });
});

describe("selectionQuery", () => {
  it("carries the cohort scope, the wave and the filters, and nothing else", () => {
    const search = new URLSearchParams("cohort=c1&vs=c2&wave=3&f=age:13..19&page=4&at=1:x");
    expect(selectionQuery(2, search).toString()).toBe(
      "wave=2&cohort=c1&vs=c2&f=age%3A13..19",
    );
    expect(selectionQuery(2, new URLSearchParams("f=age:13..19")).toString()).toBe(
      "wave=2&f=age%3A13..19",
    );
  });

  it("adds a filter request on top of a base query", () => {
    expect(addFilterQuery("age", new URLSearchParams("cohort=c1")).toString()).toBe(
      "cohort=c1&add=age",
    );
  });
});
