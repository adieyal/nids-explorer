// A pure Sankey layout for the Flows view: one stacked bar per wave, its
// segments in state order, joined by flows between adjacent waves. Heights are
// proportional to people on one scale for every wave, so a bar segment and the
// flows leaving or entering it have the same height. No dependency.

export type SankeyNode = {
  wave: number;
  state: number;
  count: number;
  y0: number;
  y1: number;
};

export type SankeyLink = {
  fromWave: number;
  source: number;
  target: number;
  count: number;
  // The band's top and bottom at the source bar and at the target bar.
  sy0: number;
  sy1: number;
  ty0: number;
  ty1: number;
};

export type SankeyLayout = {
  // Per wave, per state index (empty states have zero height).
  nodes: SankeyNode[][];
  links: SankeyLink[];
  // Pixels per person.
  scale: number;
};

export function sankeyLayout({
  waves,
  flows,
  height,
  gap,
}: {
  waves: { wave: number; counts: number[] }[];
  // from_wave, source, target, count; a weighted flow also carries its n,
  // which the layout ignores.
  flows: [number, number, number, number, (number | undefined)?][];
  height: number;
  // Space between the occupied segments of one bar.
  gap: number;
}): SankeyLayout {
  const totals = waves.map((wave) => wave.counts.reduce((a, b) => a + b, 0));
  const scale = Math.min(
    ...waves.map((wave, i) => {
      const gaps = gap * Math.max(0, wave.counts.filter((n) => n > 0).length - 1);
      return totals[i] > 0 ? (height - gaps) / totals[i] : Infinity;
    }),
  );
  const k = Number.isFinite(scale) ? scale : 0;
  const nodes = waves.map((wave) => {
    let y = 0,
      first = true;
    return wave.counts.map((count, state) => {
      if (count > 0 && !first) y += gap;
      const node = { wave: wave.wave, state, count, y0: y, y1: y + count * k };
      if (count > 0) {
        y = node.y1;
        first = false;
      }
      return node;
    });
  });
  const byWave = new Map(waves.map((wave, i) => [wave.wave, i]));
  // Where the next band leaves (out) or enters (in) each node.
  const out = nodes.map((column) => column.map((node) => node.y0)),
    into = nodes.map((column) => column.map((node) => node.y0));
  const links: SankeyLink[] = [];
  // Outgoing bands stack in target order and incoming bands in source order,
  // so no two bands cross at a bar.
  const ordered = [...flows].sort(
    (a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2],
  );
  for (const [fromWave, source, target, count] of ordered) {
    const from = byWave.get(fromWave),
      to = byWave.get(fromWave + 1);
    if (from === undefined || to === undefined || count <= 0) continue;
    const h = count * k,
      sy0 = out[from][source] ?? 0;
    out[from][source] = sy0 + h;
    links.push({ fromWave, source, target, count, sy0, sy1: sy0 + h, ty0: 0, ty1: 0 });
  }
  for (const link of [...links].sort(
    (a, b) => a.fromWave - b.fromWave || a.target - b.target || a.source - b.source,
  )) {
    const to = byWave.get(link.fromWave + 1)!,
      ty0 = into[to][link.target] ?? 0;
    into[to][link.target] = ty0 + (link.sy1 - link.sy0);
    link.ty0 = ty0;
    link.ty1 = ty0 + (link.sy1 - link.sy0);
  }
  return { nodes, links, scale: k };
}

// A flow band from x = 0 (source bar) to x = width (target bar), as an SVG path.
export function bandPath(link: SankeyLink, width: number): string {
  const mid = width / 2,
    r = (n: number) => Math.round(n * 100) / 100;
  return [
    `M0 ${r(link.sy0)}`,
    `C${mid} ${r(link.sy0)} ${mid} ${r(link.ty0)} ${width} ${r(link.ty0)}`,
    `L${width} ${r(link.ty1)}`,
    `C${mid} ${r(link.ty1)} ${mid} ${r(link.sy1)} 0 ${r(link.sy1)}`,
    "Z",
  ].join(" ");
}
