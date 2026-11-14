import { describe, expect, it } from "vitest";
import { selectionQuery } from "@/features/filters";
import {
  attritionHref,
  backendQuery,
  readAttritionParams,
  writeAttritionParams,
} from "./params";

const read = (query: string) => readAttritionParams(new URLSearchParams(query));

describe("attrition params", () => {
  it("reads the defaults from an empty URL and writes nothing back", () => {
    const params = read("");
    expect(params).toEqual({ at: null, a: [], weights: null });
    expect(writeAttritionParams(new URLSearchParams(), params).toString()).toBe("");
  });

  it("round-trips at and a and keeps the cohort", () => {
    const search = new URLSearchParams("cohort=c1&vs=c2&wave=1&f=age:0..14&at=3&a=age&a=gender");
    const params = readAttritionParams(search);
    expect(params).toEqual({ at: 3, a: ["age", "gender"], weights: null });
    expect(writeAttritionParams(search, params).toString()).toBe(
      "cohort=c1&vs=c2&wave=1&f=age%3A0..14&at=3&a=age&a=gender",
    );
  });

  it("carries weights like the cohort, and leaves it out when unweighted", () => {
    const search = new URLSearchParams("cohort=c1&wave=1&weights=cs&at=3");
    expect(readAttritionParams(search).weights).toBe("cs");
    expect(attritionHref(search, { at: 2 })).toBe("/attrition?cohort=c1&wave=1&at=2&weights=cs");
    expect(attritionHref(search, { weights: null })).toBe("/attrition?cohort=c1&wave=1&at=3");
    expect(attritionHref(new URLSearchParams("wave=1"), { weights: "cs" })).toBe(
      "/attrition?wave=1&weights=cs",
    );
    expect(read("weights=panel").weights).toBe("panel");
    expect(read("weights=").weights).toBeNull();
  });

  it("sends weights to the API", () => {
    const search = new URLSearchParams("cohort=c1&wave=1&weights=cs");
    expect(backendQuery(search, readAttritionParams(search)).toString()).toBe(
      "cohort=c1&wave=1&weights=cs",
    );
  });

  it("never writes the default wave", () => {
    expect(attritionHref(new URLSearchParams("wave=1&at=2"), { at: 4 })).toBe("/attrition?wave=1");
  });

  it("changes one parameter and leaves the rest", () => {
    const search = new URLSearchParams("cohort=c1&wave=1&a=age");
    expect(attritionHref(search, { at: 2 })).toBe("/attrition?cohort=c1&wave=1&at=2&a=age");
    expect(attritionHref(search, { a: ["age", "race"] })).toBe(
      "/attrition?cohort=c1&wave=1&a=age&a=race",
    );
  });

  it("keeps an at the API should judge, and drops text that is no number", () => {
    expect(read("at=7").at).toBe(7);
    expect(read("at=x").at).toBeNull();
  });

  it("sends the cohort part and the parameters to the API", () => {
    const search = new URLSearchParams("cohort=c1&wave=2&f=age:0..14&at=3&a=age&page=2");
    expect(backendQuery(search, readAttritionParams(search)).toString()).toBe(
      "cohort=c1&wave=2&f=age%3A0..14&page=2&at=3&a=age",
    );
  });
});

describe("the cohort page's action", () => {
  it("opens attrition for the cohort's scope, baseline and filters, and nothing else", () => {
    const search = new URLSearchParams(
      "cohort=c1&vs=c2&wave=3&f=age:13..19&t=age&view=matrix&at=1:x&page=4",
    );
    expect(attritionHref(selectionQuery(1, search))).toBe(
      "/attrition?wave=1&cohort=c1&vs=c2&f=age%3A13..19",
    );
  });
});
