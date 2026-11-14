import { describe, expect, it } from "vitest";
import { hrefFor, type Target } from "./links";

// A page with a selection of its own beside the scope.
const search = new URLSearchParams("cohort=c1&vs=c2&wave=2&f=age:20..30&page=3&module=adult");

const targets: Record<string, [Target, string]> = {
  page: [{ kind: "page", item: { label: "Attrition", path: "/attrition", keywords: [] } }, "/attrition"],
  cohort: [
    { kind: "cohort", item: { id: "c9", name: "Low income", kind: "dynamic", wave: 2 } },
    "/",
  ],
  view: [
    {
      kind: "view",
      item: { id: "v1", name: "Income", page: "overview", params: [["c", "household_income"], ["wave", "2"]] },
    },
    "/",
  ],
  "transitions view": [
    { kind: "view", item: { id: "v2", name: "Flows", page: "transitions", params: [] } },
    "/cohort",
  ],
  concept: [
    { kind: "concept", item: { key: "household_income", title: "Income", kind: "money", entity: "household", waves: [1] } },
    "/concepts/household_income",
  ],
  variable: [
    { kind: "variable", item: { module: "individual_derived", column: "bonu", label: "Bonus", waves: [1, 2] } },
    "/concepts/individual_derived.bonu",
  ],
  person: [{ kind: "person", item: { pid: 401801, gender: "female", born: 1975, waves: [1, 2, 4] } }, "/people/401801"],
  household: [{ kind: "household", item: { wave: 4, hhid: 401800, residents: 5 } }, "/households/4/401800"],
};

describe("hrefFor", () => {
  it.each(Object.entries(targets))("opens a %s at its page", (_, [target, path]) => {
    expect(new URL(hrefFor(target, search), "http://app").pathname).toBe(path);
  });

  it.each(Object.entries(targets).filter(([name]) => name !== "cohort"))(
    "carries the comparison and the cohort on a %s, and nothing else of the page",
    (_, [target]) => {
      const query = new URL(hrefFor(target, search), "http://app").searchParams;
      expect(query.get("cohort")).toBe("c1");
      expect(query.get("vs")).toBe("c2");
      for (const dropped of ["f", "page", "module"]) expect(query.has(dropped)).toBe(false);
    },
  );

  it.each(Object.entries(targets))("carries the weights on a %s", (_, [target]) => {
    const weighted = new URLSearchParams("cohort=c1&weights=cs&wave=2");
    expect(new URL(hrefFor(target, weighted), "http://app").searchParams.get("weights")).toBe("cs");
    expect(new URL(hrefFor(target, search), "http://app").searchParams.has("weights")).toBe(false);
  });

  it("makes a cohort the active one and keeps the comparison", () => {
    expect(hrefFor(targets.cohort[0], search)).toBe("/?cohort=c9&vs=c2");
  });

  it("applies a view's parameters, labelled with its id", () => {
    expect(hrefFor(targets.view[0], search)).toBe("/?cohort=c1&vs=c2&c=household_income&wave=2&view=v1");
  });

  it("carries nothing for the entire dataset", () => {
    for (const [target] of Object.values(targets))
      expect(new URL(hrefFor(target, new URLSearchParams("wave=3")), "http://app").searchParams.has("cohort")).toBe(
        target.kind === "cohort",
      );
  });
});
