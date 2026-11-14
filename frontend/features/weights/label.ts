import type { Weighting } from "@/lib/api";
import { formatNumber } from "@/ui/format";

// The only place the text of a weighting is built (docs/design/phase7.md §2.6).

// "Weighted (cross-sectional weight, wave 2)" or "Weighted (panel weight w1–w4)".
export function weightingChip(weighting: Weighting): string {
  return weighting.kind === "cs"
    ? `Weighted (cross-sectional weight, wave ${weighting.wave})`
    : `Weighted (panel weight w1–w${weighting.wave})`;
}

const POINT_ESTIMATES = "Point estimates only, without standard errors.";

// What the estimate describes and who is left out of it.
export function weightingNote(weighting: Weighting): string {
  const { covered, uncovered, unit, wave } = weighting,
    carry = `${formatNumber(covered)} of ${formatNumber(covered + uncovered)} ${unit} carry this weight`;
  if (weighting.kind === "panel")
    return `Estimates for the 2008 (wave 1) population still alive and interviewed in wave ${wave}. ${carry}. ${POINT_ESTIMATES}`;
  const reason =
    unit === "people"
      ? `aren't resident in a household that completed the wave ${wave} interview`
      : `didn't complete the wave ${wave} interview`;
  return `Estimates for the population. ${carry}; the other ${formatNumber(uncovered)} ${reason}, and are left out. ${POINT_ESTIMATES}`;
}

// Across waves each wave is weighted by its own weight, so there is no single
// chip. Null unless every wave says how it was weighted.
export function acrossWavesNote(weightings: readonly (Weighting | null | undefined)[]): string | null {
  if (!weightings.length || weightings.some((w) => !w)) return null;
  return `Weighted: each wave by its own cross-sectional weight. ${POINT_ESTIMATES}`;
}

// The dot diagram is never weighted (docs/design/phase7.md §2.2).
export const INDIVIDUALS_NOTE =
  "Individuals are sample members; weights apply to Flows and Matrix.";
