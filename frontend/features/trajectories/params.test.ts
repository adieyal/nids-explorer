import { describe, expect, it } from "vitest";
import {
  backendQuery,
  matrixPair,
  parseAt,
  parseConcept,
  readTrajectoryParams,
  trajectoryHref,
  writeTrajectoryParams,
  type TrajectoryParams,
} from "./params";

const read = (query: string) => readTrajectoryParams(new URLSearchParams(query));

describe("trajectory params", () => {
  it("reads the defaults from an empty URL and writes nothing back", () => {
    const params = read("");
    expect(params).toEqual({
      t: null,
      view: "sankey",
      from: null,
      to: null,
      pct: "row",
      at: [],
      page: 1,
    });
    expect(writeTrajectoryParams(new URLSearchParams(), params).toString()).toBe("");
  });

  it("round-trips every parameter and keeps the cohort", () => {
    const query =
      "wave=2&f=age%3A13..19&t=household_income%3Abins%3Dbaseline&view=matrix&from=2&to=4&pct=col&at=2%3A2000..%3C5000&at=3%3A*missing&page=3";
    const search = new URLSearchParams(query),
      params = read(query);
    expect(params).toEqual({
      t: { concept: "household_income", bins: "baseline" },
      view: "matrix",
      from: 2,
      to: 4,
      pct: "col",
      at: [
        { wave: 2, state: "2000..<5000" },
        { wave: 3, state: "*missing" },
      ],
      page: 3,
    } satisfies TrajectoryParams);
    const written = writeTrajectoryParams(search, params);
    expect(written.toString()).toBe(search.toString());
    expect(readTrajectoryParams(written)).toEqual(params);
  });

  it("parses concepts with an optional binning", () => {
    expect(parseConcept("age")).toEqual({ concept: "age", bins: null });
    expect(parseConcept("age:bins=wave")).toEqual({ concept: "age", bins: "wave" });
    expect(parseConcept("age:bins=deciles")).toBeNull();
    expect(parseConcept("age:by=x")).toBeNull();
    expect(parseConcept("")).toBeNull();
  });

  it("keeps an unreadable concept as written, so the API can object", () => {
    expect(read("t=age:bins=deciles").t).toEqual({ concept: "age:bins=deciles", bins: null });
  });

  it("parses at= with keys that hold colons and drops bad ones", () => {
    expect(parseAt("1:a:b")).toEqual({ wave: 1, state: "a:b" });
    expect(parseAt("5:employed")).toBeNull();
    expect(parseAt("1:")).toBeNull();
    expect(parseAt("employed")).toBeNull();
    // One state per wave, in wave order.
    expect(read("at=3:x&at=1:y&at=3:z").at).toEqual([
      { wave: 1, state: "y" },
      { wave: 3, state: "x" },
    ]);
  });

  it("falls back to defaults for unknown values", () => {
    const params = read("view=table&from=7&pct=sideways&page=0");
    expect(params.view).toBe("sankey");
    expect(params.from).toBeNull();
    expect(params.pct).toBe("row");
    expect(params.page).toBe(1);
  });

  it("starts the people list again when the concept or selection changes", () => {
    const search = new URLSearchParams("wave=2&at=2:employed&page=4&view=dots");
    expect(trajectoryHref(search, { t: { concept: "age", bins: null } })).toBe(
      "/cohort?wave=2&t=age&view=dots",
    );
    expect(trajectoryHref(search, { at: [{ wave: 3, state: "x" }] })).toBe(
      "/cohort?wave=2&view=dots&at=3%3Ax",
    );
    expect(trajectoryHref(search, { view: "sankey" })).toBe(
      "/cohort?wave=2&at=2%3Aemployed&page=4",
    );
    expect(trajectoryHref(new URLSearchParams(), {})).toBe("/cohort");
  });

  it("sends only the cohort and the concept to the API", () => {
    const query = backendQuery(
      new URLSearchParams("wave=2&f=a&cohort=c1&t=age&view=dots&at=1:x&page=2&from=1&to=2&pct=col&pid=4"),
    );
    expect(query.toString()).toBe("wave=2&f=a&cohort=c1&t=age");
  });

  it("picks the API's default matrix pair", () => {
    expect(matrixPair({ from: null, to: null }, 1)).toEqual({ from: 1, to: 2 });
    expect(matrixPair({ from: null, to: null }, 4)).toEqual({ from: 3, to: 4 });
    expect(matrixPair({ from: 1, to: null }, 4)).toEqual({ from: 1, to: 2 });
    expect(matrixPair({ from: 1, to: 3 }, 4)).toEqual({ from: 1, to: 3 });
  });
});
