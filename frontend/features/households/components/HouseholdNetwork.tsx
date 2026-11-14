import Link from "next/link";
import { href } from "@/lib/api";
import { Disclosure, EmptyState, Panel, WAVES, formatNumber } from "@/ui";
import type { Network } from "../api";
import {
  COLUMN_GAP,
  HEADER_HEIGHT,
  MARGIN,
  NODE_HEIGHT,
  NODE_WIDTH,
  layoutNetwork,
} from "../network-layout";
import styles from "./HouseholdNetwork.module.css";

const residents = (count: number) =>
  `${formatNumber(count)} ${count === 1 ? "resident" : "residents"}`;
const MAX_STROKE = 6;

// "Household over time" (docs/design/phase6.md §12.2): the anchor's component
// of linked households as columns by wave. A link's width is its shared
// residents; a solid link is the pair's continuation. `scope` is the URL's
// cohort scope, which the links carry.
export function HouseholdNetwork({
  network,
  scope,
}: {
  network: Network;
  scope: URLSearchParams;
}) {
  const { nodes, links, anchor } = network;
  if (nodes.length === 1)
    return (
      <Panel title="Household over time">
        <EmptyState title="This household has no linked households in other waves" />
      </Panel>
    );
  const layout = layoutNetwork(network),
    mainLine = new Set(network.main_line),
    outgoing = nodes.map((_, node) => links.filter(([first]) => first === node).length),
    incoming = nodes.map((_, node) => links.filter(([, second]) => second === node).length),
    caption = (node: number) =>
      outgoing[node] > 1 && incoming[node] > 1
        ? "Split and merged"
        : outgoing[node] > 1
          ? "Split"
          : incoming[node] > 1
            ? "Merged"
            : null,
    pageOf = (node: number) => href(`/households/${nodes[node][0]}/${nodes[node][1]}`, scope),
    label = (node: number) => `W${nodes[node][0]} · Household ${nodes[node][1]}`,
    sharedText = (shared: number[]) => `${residents(shared.length)}: ${shared.join(", ")}`,
    // Drawn left to right, top to bottom, so Tab follows the visual order.
    tabOrder = nodes
      .map((_, node) => node)
      .sort((a, b) => layout.nodes[a].x - layout.nodes[b].x || layout.nodes[a].y - layout.nodes[b].y),
    columnX = (wave: number) => MARGIN + (wave - 1) * (NODE_WIDTH + COLUMN_GAP);
  return (
    <Panel title="Household over time">
      <div className={styles.body}>
        <div className={styles.scroll} tabIndex={0} role="region" aria-label="Households linked across waves">
          <svg
            className={styles.network}
            width={layout.width}
            height={layout.height}
            viewBox={`0 0 ${layout.width} ${layout.height}`}
            role="group"
            aria-label="Linked households by wave"
          >
            {WAVES.map((w) => (
              <text
                key={w}
                className={styles.wave}
                x={columnX(w) + NODE_WIDTH / 2}
                y={HEADER_HEIGHT / 2 + 4}
                textAnchor="middle"
              >
                W{w}
              </text>
            ))}
            {links.map(([first, second, shared, continues]) => {
              const from = layout.nodes[first],
                to = layout.nodes[second],
                startX = from.x + NODE_WIDTH,
                midX = (startX + to.x) / 2,
                startY = from.y + NODE_HEIGHT / 2,
                endY = to.y + NODE_HEIGHT / 2;
              return (
                <path
                  key={`${first}-${second}`}
                  className={styles.link}
                  data-continues={continues ? "" : undefined}
                  d={`M${startX},${startY} C${midX},${startY} ${midX},${endY} ${to.x},${endY}`}
                  strokeWidth={Math.min(MAX_STROKE, 1 + shared.length)}
                >
                  <title>{sharedText(shared)}</title>
                </path>
              );
            })}
            {tabOrder.map((node) => {
              const [wave, hhid, people] = nodes[node],
                { x, y } = layout.nodes[node],
                note = caption(node);
              return (
                <g key={node}>
                  <Link href={pageOf(node)} aria-current={node === anchor ? "page" : undefined}>
                    <rect
                      className={styles.node}
                      data-anchor={node === anchor ? "" : undefined}
                      data-main-line={mainLine.has(node) ? "" : undefined}
                      x={x}
                      y={y}
                      width={NODE_WIDTH}
                      height={NODE_HEIGHT}
                      rx={6}
                    />
                    <text className={styles.title} x={x + NODE_WIDTH / 2} y={y + 17} textAnchor="middle">
                      Household {hhid}
                    </text>
                    <text className={styles.meta} x={x + NODE_WIDTH / 2} y={y + 32} textAnchor="middle">
                      {residents(people.length)}
                    </text>
                    <title>{`Wave ${wave}, household ${hhid}`}</title>
                  </Link>
                  {note ? (
                    <text className={styles.caption} x={x + NODE_WIDTH / 2} y={y + NODE_HEIGHT + 14} textAnchor="middle">
                      {note}
                    </text>
                  ) : null}
                </g>
              );
            })}
          </svg>
        </div>
        <ul className={styles.legend}>
          <li>
            <span className={styles.keyLine} aria-hidden="true" />
            Continues
          </li>
          <li>
            <span className={styles.keyLine} data-dashed="" aria-hidden="true" />
            Linked, does not continue
          </li>
          <li>
            <span className={styles.keyNode} aria-hidden="true" />
            Main line
          </li>
        </ul>
        <Disclosure summary="Show as table">
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">From</th>
                <th scope="col">To</th>
                <th scope="col">Shared residents</th>
                <th scope="col">Continues</th>
              </tr>
            </thead>
            <tbody>
              {links.map(([first, second, shared, continues]) => (
                <tr key={`${first}-${second}`}>
                  <td>
                    <Link href={pageOf(first)}>{label(first)}</Link>
                  </td>
                  <td>
                    <Link href={pageOf(second)}>{label(second)}</Link>
                  </td>
                  <td>{sharedText(shared)}</td>
                  <td>{continues ? "Yes" : "No"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Disclosure>
      </div>
    </Panel>
  );
}
