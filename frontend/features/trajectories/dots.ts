// The Individuals view's layout: one square dot per person per wave, in four
// wave columns that always fit the panel width. People sit in horizontal state
// bands shared by the four columns; within a band, dots are ordered by their
// four-wave path, so each path group is contiguous in every column.

// Dots are always at least 3 px with a 1 px gap (MIN_PITCH), and the columns
// always fit the width, so a larger cohort makes the chart taller. DOT_CAP keeps
// it near 1,200 px tall on a 390 px screen (17 dots per row in a 69 px column);
// above it the view is not drawn and the page offers Flows and Matrix instead.
export const DOT_CAP = 5000;
export const MIN_PITCH = 4;
const MAX_PITCH = 12;
// The tallest layout chosen while dots can still grow; small cohorts get
// larger dots until they reach it.
const TARGET_HEIGHT = 420;
export const COLUMN_GAP = 16;
// Room above each band for its label.
export const BAND_HEAD = 20;
const BAND_GAP = 8;

export type DotPath = { states: readonly number[]; count: number };
// A run of dots in one band of one column: `count` people of path `path`
// (an index into the layout's sorted paths) from dot `start`.
export type DotGroup = { path: number; start: number; count: number };
export type DotBand = { state: number; top: number; height: number };

export type DotLayout = {
  pitch: number;
  size: number;
  perRow: number;
  columnWidth: number;
  // The left edge of each wave column.
  columns: number[];
  bands: DotBand[];
  height: number;
  // Per wave index, per state index.
  groups: DotGroup[][][];
  paths: DotPath[];
};

const compare = (a: DotPath, b: DotPath) => {
  for (let i = 0; i < a.states.length; i++)
    if (a.states[i] !== b.states[i]) return a.states[i] - b.states[i];
  return 0;
};

export function dotLayout(
  input: readonly DotPath[],
  stateCount: number,
  width: number,
): DotLayout {
  const paths = [...input].filter((p) => p.count > 0).sort(compare),
    waves = paths[0]?.states.length ?? 4,
    columnWidth = Math.max(MIN_PITCH, Math.floor((width - COLUMN_GAP * (waves - 1)) / waves));
  // People per state per wave.
  const counts = Array.from({ length: waves }, () => new Array<number>(stateCount).fill(0));
  for (const path of paths)
    path.states.forEach((state, w) => (counts[w][state] += path.count));
  const largest = Array.from({ length: stateCount }, (_, s) =>
    Math.max(0, ...counts.map((column) => column[s])),
  );
  const states = largest.flatMap((n, s) => (n > 0 ? [s] : []));
  const heightAt = (pitch: number) => {
    const perRow = Math.max(1, Math.floor((columnWidth + 1) / pitch));
    return states.reduce(
      (sum, s) => sum + BAND_HEAD + Math.ceil(largest[s] / perRow) * pitch + BAND_GAP,
      0,
    );
  };
  let pitch = MIN_PITCH;
  for (let p = MAX_PITCH; p >= MIN_PITCH; p--)
    if (heightAt(p) <= TARGET_HEIGHT) {
      pitch = p;
      break;
    }
  const perRow = Math.max(1, Math.floor((columnWidth + 1) / pitch));
  const bands: DotBand[] = [];
  let top = 0;
  for (const s of states) {
    const height = BAND_HEAD + Math.ceil(largest[s] / perRow) * pitch;
    bands.push({ state: s, top, height });
    top += height + BAND_GAP;
  }
  const groups = Array.from({ length: waves }, () =>
    Array.from({ length: stateCount }, (): DotGroup[] => []),
  );
  const next = Array.from({ length: waves }, () => new Array<number>(stateCount).fill(0));
  paths.forEach((path, index) =>
    path.states.forEach((state, w) => {
      groups[w][state].push({ path: index, start: next[w][state], count: path.count });
      next[w][state] += path.count;
    }),
  );
  return {
    pitch,
    size: pitch - 1,
    perRow,
    columnWidth,
    columns: Array.from({ length: waves }, (_, w) => w * (columnWidth + COLUMN_GAP)),
    bands,
    height: Math.max(0, top - BAND_GAP),
    groups,
    paths,
  };
}

// The top-left corner of dot `index` of a band in wave column `wave`.
export function dotPosition(layout: DotLayout, wave: number, band: DotBand, index: number) {
  return {
    x: layout.columns[wave] + (index % layout.perRow) * layout.pitch,
    y: band.top + BAND_HEAD + Math.floor(index / layout.perRow) * layout.pitch,
  };
}

// The path group under the point (x, y), or null between dots.
export function dotAt(
  layout: DotLayout,
  x: number,
  y: number,
): { wave: number; path: number } | null {
  const wave = layout.columns.findIndex(
    (left) => x >= left && x < left + layout.perRow * layout.pitch,
  );
  const band = layout.bands.find(
    (b) => y >= b.top + BAND_HEAD && y < b.top + b.height,
  );
  if (wave < 0 || !band) return null;
  const col = Math.floor((x - layout.columns[wave]) / layout.pitch),
    row = Math.floor((y - band.top - BAND_HEAD) / layout.pitch),
    index = row * layout.perRow + col;
  const group = layout.groups[wave][band.state].find(
    (g) => index >= g.start && index < g.start + g.count,
  );
  return group ? { wave, path: group.path } : null;
}
