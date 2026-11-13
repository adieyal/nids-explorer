import { CATEGORICAL, DECEASED, MISSING, type LegendItem, type Slot } from "@/ui/charts";
import type { TrajectoryState } from "./api";

type Swatch = LegendItem["slot"];

// How a trajectory state is drawn and named. Value states (and *other) take
// the categorical slots in state order, never by rank; the special states are
// neutral: hatched (missing), cross-hatched (deceased) or hollow (no evidence).
export type StateView = {
  key: string;
  label: string;
  kind: TrajectoryState["kind"];
  swatch: Swatch;
  // The solid colour for canvas and SVG marks.
  fill: string;
};

// The catalogue's labels for the special states (`trajectory_states`).
export type SpecialLabels = Record<string, string>;

const SPECIAL: Partial<Record<TrajectoryState["kind"], Swatch>> = {
  missing: "missing",
  deceased: "deceased",
  no_evidence: "no_evidence",
};

export function stateViews(
  states: TrajectoryState[],
  labels: SpecialLabels,
): StateView[] {
  return states.map((state, index) => {
    const special = SPECIAL[state.kind],
      swatch: Swatch = special ?? (Math.min(index + 1, 8) as Slot);
    return {
      key: state.key,
      label: state.label ?? labels[state.key] ?? state.key,
      kind: state.kind,
      swatch,
      fill:
        typeof swatch === "number"
          ? CATEGORICAL[swatch - 1]
          : swatch === "deceased"
            ? DECEASED
            : MISSING,
    };
  });
}

// The states that hold anyone in any wave, by index.
export function occupied(waves: { counts: number[] }[], count: number): number[] {
  return Array.from({ length: count }, (_, i) => i).filter((i) =>
    waves.some((wave) => (wave.counts[i] ?? 0) > 0),
  );
}
