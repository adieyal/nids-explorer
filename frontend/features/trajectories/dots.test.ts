import { describe, expect, it } from "vitest";
import fixture from "../../../tests/fixtures/trajectories/dots.json";
import { dotsSchema } from "./api";
import { DOT_CAP, MIN_PITCH, dotAt, dotLayout, dotPosition } from "./dots";

const data = dotsSchema.parse(fixture);
const paths = data.dots.paths.map(([a, b, c, d, count]) => ({ states: [a, b, c, d], count }));

// Scales the fixture's paths so the cohort holds `size` people.
function scaled(size: number) {
  const total = paths.reduce((n, p) => n + p.count, 0);
  return paths.map((p) => ({ ...p, count: Math.max(1, Math.round((p.count * size) / total)) }));
}

describe("dot layout", () => {
  it("places each path group contiguously in every column", () => {
    const layout = dotLayout(scaled(800), data.states.length, 900);
    layout.groups.forEach((column) =>
      column.forEach((groups) => {
        let next = 0;
        const seen = new Set<number>();
        for (const group of groups) {
          expect(group.start).toBe(next);
          expect(seen.has(group.path)).toBe(false);
          seen.add(group.path);
          next += group.count;
        }
      }),
    );
  });

  it("keeps dots at least 3 px and inside the width at the cap on a 390 px screen", () => {
    const width = 326,
      layout = dotLayout(scaled(DOT_CAP), data.states.length, width);
    expect(layout.pitch).toBeGreaterThanOrEqual(MIN_PITCH);
    expect(layout.size).toBeGreaterThanOrEqual(3);
    const right = layout.columns[3] + layout.perRow * layout.pitch - 1;
    expect(right).toBeLessThanOrEqual(width);
    expect(layout.height).toBeLessThan(2000);
  });

  it("gives a small cohort larger dots", () => {
    expect(dotLayout(scaled(106), data.states.length, 900).size).toBeGreaterThan(3);
  });

  it("finds the path group under a dot", () => {
    const layout = dotLayout(scaled(500), data.states.length, 600),
      band = layout.bands[0],
      group = layout.groups[1][band.state][0],
      { x, y } = dotPosition(layout, 1, band, group.start);
    expect(dotAt(layout, x + 1, y + 1)).toEqual({ wave: 1, path: group.path });
    expect(dotAt(layout, x + 1, band.top + 1)).toBeNull();
  });
});
