import { describe, expect, it } from "vitest";
import fixture from "../../../tests/fixtures/trajectories/sankey.json";
import { sankeySchema } from "./api";
import { bandPath, sankeyLayout } from "./sankey";

const data = sankeySchema.parse(fixture);
const HEIGHT = 360,
  GAP = 3;
const layout = sankeyLayout({ waves: data.waves, flows: data.flows, height: HEIGHT, gap: GAP });

describe("sankey layout", () => {
  it("makes node heights proportional to people on one scale", () => {
    for (const column of layout.nodes)
      for (const node of column)
        expect(node.y1 - node.y0).toBeCloseTo(node.count * layout.scale, 6);
  });

  it("fits every bar in the height, with gaps only between occupied segments", () => {
    layout.nodes.forEach((column, w) => {
      const occupied = column.filter((node) => node.count > 0),
        bottom = Math.max(...occupied.map((node) => node.y1));
      expect(bottom).toBeLessThanOrEqual(HEIGHT + 1e-6);
      occupied.slice(1).forEach((node, i) =>
        expect(node.y0 - occupied[i].y1).toBeCloseTo(GAP, 6),
      );
      expect(column.map((node) => node.count)).toEqual(data.waves[w].counts);
    });
  });

  it("conserves people: the bands leaving and entering a segment fill it exactly", () => {
    expect(layout.links).toHaveLength(data.flows.length);
    layout.nodes.forEach((column, w) =>
      column.forEach((node) => {
        if (node.count === 0) return;
        const leaving = layout.links.filter(
            (l) => l.fromWave === node.wave && l.source === node.state,
          ),
          entering = layout.links.filter(
            (l) => l.fromWave + 1 === node.wave && l.target === node.state,
          );
        if (w < layout.nodes.length - 1) {
          expect(leaving.reduce((n, l) => n + l.count, 0)).toBe(node.count);
          expect(Math.min(...leaving.map((l) => l.sy0))).toBeCloseTo(node.y0, 6);
          expect(Math.max(...leaving.map((l) => l.sy1))).toBeCloseTo(node.y1, 6);
        }
        if (w > 0) {
          expect(entering.reduce((n, l) => n + l.count, 0)).toBe(node.count);
          expect(Math.min(...entering.map((l) => l.ty0))).toBeCloseTo(node.y0, 6);
          expect(Math.max(...entering.map((l) => l.ty1))).toBeCloseTo(node.y1, 6);
        }
      }),
    );
  });

  it("draws a closed band between the two bars", () => {
    const path = bandPath(layout.links[0], 100);
    expect(path.startsWith("M0 ")).toBe(true);
    expect(path.endsWith("Z")).toBe(true);
    expect(path).toContain("L100 ");
  });
});
