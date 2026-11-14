import { describe, expect, it } from "vitest";
import { readWeights } from "./params";

describe("readWeights", () => {
  it("reads cs and panel", () => {
    expect(readWeights(new URLSearchParams("weights=cs"))).toBe("cs");
    expect(readWeights({ weights: "panel" })).toBe("panel");
  });

  it("is null without weights, with an empty value or with another value", () => {
    expect(readWeights(new URLSearchParams("wave=2"))).toBeNull();
    expect(readWeights(new URLSearchParams("weights="))).toBeNull();
    expect(readWeights(new URLSearchParams("weights=household"))).toBeNull();
  });
});
