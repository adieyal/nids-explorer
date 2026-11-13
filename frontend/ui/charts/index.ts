// Chart primitives (docs/audits/design-2026-11-13.md §3.3, §3.4). Data comes in
// as props; nothing here fetches.
export { BarList, type BarRow } from "./BarList";
export { StackedBars, type StackedRow, type StackedState } from "./StackedBars";
export { Heatmap, type Basis } from "./Heatmap";
export { WaveRuler } from "./WaveRuler";
export { WaveGrid, type WaveGridGap, type WaveGridRow } from "./WaveGrid";
export { Sparkline } from "./Sparkline";
export { Legend, type LegendItem } from "./Legend";
export {
  CATEGORICAL,
  DECEASED,
  DIVERGING,
  MISSING,
  SEQUENTIAL,
  WAVE_COLOURS,
  slotColour,
  textOn,
  type Slot,
  type Swatch,
} from "./palette";
