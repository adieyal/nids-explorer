import { describe, expect, it } from "vitest";
import type { Weighting } from "@/lib/api";
import { acrossWavesNote, weightingChip, weightingNote } from "./label";

const NBSP = " ";
const cs: Weighting = {
  kind: "cs",
  concept: "household_weight",
  wave: 2,
  unit: "people",
  covered: 29373,
  uncovered: 5843,
  population: 50771827,
};
const panel: Weighting = {
  kind: "panel",
  concept: "panel_weight",
  wave: 4,
  unit: "people",
  covered: 21702,
  uncovered: 9439,
  population: 45000000,
};

describe("weightingChip", () => {
  it("names the weight and its wave", () => {
    expect(weightingChip(cs)).toBe("Weighted (cross-sectional weight, wave 2)");
    expect(weightingChip(panel)).toBe("Weighted (panel weight w1–w4)");
  });
});

describe("weightingNote", () => {
  it("says who carries a cross-sectional weight and who is left out", () => {
    expect(weightingNote(cs)).toBe(
      `Estimates for the population. 29${NBSP}373 of 35${NBSP}216 people carry this weight; the other 5${NBSP}843 aren't resident in a household that completed the wave 2 interview, and are left out. Point estimates only, without standard errors.`,
    );
  });

  it("describes the wave-1 population for a panel weight", () => {
    expect(weightingNote(panel)).toBe(
      `Estimates for the 2008 (wave 1) population still alive and interviewed in wave 4. 21${NBSP}702 of 31${NBSP}141 people carry this weight. Point estimates only, without standard errors.`,
    );
  });

  it("names households when the unit is households", () => {
    expect(weightingNote({ ...cs, unit: "households", covered: 7000, uncovered: 296 })).toContain(
      `7${NBSP}000 of 7${NBSP}296 households carry this weight; the other 296 didn't complete the wave 2 interview`,
    );
  });
});

describe("acrossWavesNote", () => {
  it("is said only when every wave says how it was weighted", () => {
    expect(acrossWavesNote([cs, cs])).toContain("each wave by its own cross-sectional weight");
    expect(acrossWavesNote([cs, null])).toBeNull();
    expect(acrossWavesNote([cs, undefined])).toBeNull();
    expect(acrossWavesNote([])).toBeNull();
  });
});
