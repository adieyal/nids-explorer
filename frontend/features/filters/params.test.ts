import { describe, expect, it } from "vitest";
import { addFilterQuery, withoutAdd } from "./params";

describe("add= parameter", () => {
  it("asks the overview to open a filter and leaves the rest of the URL alone", () => {
    const query = addFilterQuery("adult.a_marstt");
    expect(query.toString()).toBe("add=adult.a_marstt");
    const search = new URLSearchParams("wave=2&f=age:13..19&add=adult.a_marstt");
    expect(withoutAdd(search).toString()).toBe("wave=2&f=age%3A13..19");
    expect(search.has("add")).toBe(true);
  });
});
