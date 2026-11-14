import type { Network } from "./api";

// Geometry of the household network (docs/design/phase6.md §12.2), in SVG
// pixels. A node's `y` is its top; captions ("Split", "Merged") sit in the gap
// under it.
export const NODE_WIDTH = 120,
  NODE_HEIGHT = 40,
  COLUMN_GAP = 80,
  ROW_GAP = 32,
  MARGIN = 8,
  HEADER_HEIGHT = 28;

const COLUMNS = 4;

export type NetworkLayout = {
  nodes: { x: number; y: number }[];
  width: number;
  height: number;
};

// Columns are the waves. Each column starts ordered by hhid; then two sweeps
// reorder it by the barycentre (the mean row) of the nodes it links to: left to
// right against the previous column, then right to left against the next. A
// node with no link in the reference column keeps its row; ties go to the
// lower hhid. Columns are centred on the tallest, which sets the height.
export function layoutNetwork(network: Network): NetworkLayout {
  const { nodes, links } = network,
    column = (node: number) => nodes[node][0] - 1,
    hhid = (node: number) => nodes[node][1];
  const neighbours: number[][] = nodes.map(() => []);
  for (const [first, second] of links) {
    neighbours[first].push(second);
    neighbours[second].push(first);
  }
  const columns: number[][] = Array.from({ length: COLUMNS }, () => []);
  nodes.forEach((_, node) => columns[column(node)].push(node));
  for (const nodesIn of columns) nodesIn.sort((a, b) => hhid(a) - hhid(b));

  const row = new Map<number, number>();
  const rowsOf = () => columns.forEach((nodesIn) => nodesIn.forEach((node, at) => row.set(node, at)));
  rowsOf();
  const sweep = (order: number[], towards: number) => {
    for (const at of order) {
      const barycentre = (node: number) => {
        const linked = neighbours[node].filter((other) => column(other) === at + towards);
        return linked.length
          ? linked.reduce((sum, other) => sum + (row.get(other) ?? 0), 0) / linked.length
          : (row.get(node) ?? 0);
      };
      const keyed = new Map(columns[at].map((node) => [node, barycentre(node)]));
      columns[at].sort((a, b) => (keyed.get(a) ?? 0) - (keyed.get(b) ?? 0) || hhid(a) - hhid(b));
      rowsOf();
    }
  };
  sweep([1, 2, 3], -1);
  sweep([2, 1, 0], 1);

  const pitch = NODE_HEIGHT + ROW_GAP,
    tallest = Math.max(...columns.map((nodesIn) => nodesIn.length)),
    body = tallest * pitch - ROW_GAP,
    positions = nodes.map(() => ({ x: 0, y: 0 }));
  columns.forEach((nodesIn, at) => {
    const top = HEADER_HEIGHT + MARGIN + (body - (nodesIn.length * pitch - ROW_GAP)) / 2;
    nodesIn.forEach((node, place) => {
      positions[node] = { x: MARGIN + at * (NODE_WIDTH + COLUMN_GAP), y: top + place * pitch };
    });
  });
  return {
    nodes: positions,
    width: 2 * MARGIN + COLUMNS * NODE_WIDTH + (COLUMNS - 1) * COLUMN_GAP,
    height: HEADER_HEIGHT + 2 * MARGIN + body + ROW_GAP / 2,
  };
}
