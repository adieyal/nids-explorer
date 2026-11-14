import { describe, expect, it } from "vitest";
import {
  formatBucketLabel,
  formatConceptNumber,
  formatDecimal,
  formatEstimate,
  formatMoney,
  formatNumber,
  formatPercent,
  formatRange,
  number,
} from "./format";

const NBSP = " ";

describe("formatEstimate", () => {
  it("rounds to three significant figures behind an approximation sign", () => {
    expect(formatEstimate(50771827)).toBe(`≈50${NBSP}800${NBSP}000`);
    expect(formatEstimate(11234567)).toBe(`≈11${NBSP}200${NBSP}000`);
    expect(formatEstimate(7258734)).toBe(`≈7${NBSP}260${NBSP}000`);
    expect(formatEstimate(123456)).toBe(`≈123${NBSP}000`);
  });

  it("keeps small numbers whole and rounds up at the boundary", () => {
    expect(formatEstimate(0)).toBe("≈0");
    expect(formatEstimate(812)).toBe("≈812");
    expect(formatEstimate(1234)).toBe(`≈1${NBSP}230`);
    expect(formatEstimate(999999)).toBe(`≈1${NBSP}000${NBSP}000`);
  });
});

describe("ui/format", () => {
  it("groups thousands with a no-break space", () => {
    expect(formatNumber(52764)).toBe(`52${NBSP}764`);
    expect(formatNumber(1234567)).toBe(`1${NBSP}234${NBSP}567`);
    expect(formatNumber(999)).toBe("999");
    expect(formatNumber(4826.6)).toBe(`4${NBSP}827`);
  });

  it("formats shares as percentages with a decimal point", () => {
    expect(formatPercent(0.328)).toBe("32.8%");
    expect(formatPercent(0.279, 0)).toBe("28%");
    expect(formatPercent(1)).toBe("100.0%");
    expect(formatPercent(0.0005, 2)).toBe("0.05%");
  });

  it("formats rand as whole numbers unless cents are asked for", () => {
    expect(formatMoney(3947.53)).toBe(`R3${NBSP}948`);
    expect(formatMoney(1670)).toBe(`R1${NBSP}670`);
    expect(formatMoney(3947.53, { cents: true })).toBe(`R3${NBSP}947.53`);
    expect(formatMoney(-250)).toBe("-R250");
  });

  it("never uses a decimal comma", () => {
    for (const text of [
      formatPercent(0.32812, 3),
      formatMoney(12345.5, { cents: true }),
      formatRange(0.5, 1234.25),
    ])
      expect(text).not.toMatch(/\d,\d/);
  });

  it("formats ranges with open and exclusive bounds", () => {
    expect(formatRange(13, 19)).toBe("13–19");
    expect(formatRange(13, 20, { exclusiveUpper: true })).toBe("13 to < 20");
    expect(formatRange(60, null)).toBe("≥ 60");
    expect(formatRange(null, 18)).toBe("≤ 18");
    expect(formatRange(null, 18, { exclusiveUpper: true })).toBe("< 18");
    expect(formatRange(1000, 25000)).toBe(`1${NBSP}000–25${NBSP}000`);
    expect(() => formatRange(null, null)).toThrow();
  });

  it("keeps fractions with a decimal point", () => {
    expect(formatDecimal(1500.25)).toBe(`1${NBSP}500.25`);
    expect(formatDecimal(13)).toBe("13");
    expect(formatDecimal(0.123456789)).toBe("0.123457");
  });

  it("keeps number() for legacy callers", () => {
    expect(number(52764)).toBe(`52${NBSP}764`);
    expect(number(null)).toBe("Not recorded");
  });
});

describe("calendar years", () => {
  it("print without a group separator when the unit is year", () => {
    expect(formatConceptNumber(1967, "year")).toBe("1967");
    expect(formatBucketLabel("1,960–1,969", "year")).toBe("1960–1969");
  });

  it("group every other value as before", () => {
    expect(formatConceptNumber(1967, "years")).toBe(`1${NBSP}967`);
    expect(formatConceptNumber(1967, undefined)).toBe(`1${NBSP}967`);
    expect(formatBucketLabel("R2,000–<5,000", "")).toBe(`R2${NBSP}000–<5${NBSP}000`);
  });
});
