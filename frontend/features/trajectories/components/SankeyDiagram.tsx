import type { CSSProperties } from "react";
import { Disclosure, formatNumber, formatPercent } from "@/ui";
import { Legend, textOn } from "@/ui/charts";
import { MISSING_REASON_LABELS } from "@/lib/api";
import type { SankeyTrajectory } from "../api";
import type { At } from "../params";
import { bandPath, sankeyLayout } from "../sankey";
import { occupied, stateViews, type SpecialLabels, type StateView } from "../states";
import styles from "./SankeyDiagram.module.css";
import tables from "./Tables.module.css";

// The plot's height in CSS pixels; the bars and the flows share it.
export const SANKEY_HEIGHT = 360;
const GAP = 3;
// Segments at least this tall carry their share as a direct label.
const LABEL_HEIGHT = 18;
// Taller ones carry the count above the share.
const COUNT_HEIGHT = 36;
// The flow SVGs are drawn this wide and stretched to their column.
const FLOW_WIDTH = 100;

const same = (a: At, b: At) => a.wave === b.wave && a.state === b.state;

// Flows (the default trajectory view): one 100 % stacked bar per wave, joined
// by flows between adjacent waves whose width is proportional to people. Every
// segment and flow is a link to its people (`hrefFor`). `selected` is the
// current people selection, which stays highlighted. Server-rendered: no
// client JavaScript.
export function SankeyDiagram({
  data,
  labels,
  hrefFor,
  selected = [],
}: {
  data: SankeyTrajectory;
  labels: SpecialLabels;
  hrefFor: (at: At[]) => string;
  selected?: At[];
}) {
  const views = stateViews(data.states, labels),
    shown = occupied(data.waves, views.length),
    layout = sankeyLayout({
      waves: data.waves,
      flows: data.flows,
      height: SANKEY_HEIGHT,
      gap: GAP,
    }),
    size = data.size;
  const at = (wave: number, state: number): At => ({
    wave,
    state: views[state].key,
  });
  const isSelected = (ats: At[]) =>
    selected.length === ats.length && ats.every((a) => selected.some((b) => same(a, b)));
  const pct = (n: number, of: number) => (of > 0 ? formatPercent(n / of) : "–");

  return (
    <figure className={styles.sankey}>
      <Legend
        items={shown.map((i) => ({ label: views[i].label, slot: views[i].swatch }))}
      />
      <div
        className={styles.chart}
        data-selection={selected.length ? "" : undefined}
        style={{ "--plot-height": `${SANKEY_HEIGHT}px` } as CSSProperties}
      >
        {data.waves.map((wave, w) => (
          <div
            key={`head-${wave.wave}`}
            className={styles.head}
            style={{ gridColumn: 2 * w + 1 }}
          >
            W{wave.wave}
            {wave.wave === data.baseline_wave ? (
              <span className={styles.baseline}>baseline</span>
            ) : null}
          </div>
        ))}
        {data.waves.map((wave, w) => (
          <div
            key={`bar-${wave.wave}`}
            className={styles.bar}
            style={{ gridColumn: 2 * w + 1 }}
            role="group"
            aria-label={`Wave ${wave.wave}`}
          >
            {layout.nodes[w].map((node) => {
              if (node.count === 0) return null;
              const view = views[node.state],
                height = node.y1 - node.y0,
                text = `Wave ${wave.wave}, ${view.label}: ${formatNumber(node.count)} (${pct(node.count, size)})`;
              return (
                <a
                  key={view.key}
                  href={hrefFor([at(wave.wave, node.state)])}
                  className={styles.segment}
                  data-swatch={typeof view.swatch === "number" ? "slot" : view.swatch}
                  data-selected={isSelected([at(wave.wave, node.state)]) ? "" : undefined}
                  title={text}
                  aria-label={text}
                  style={{
                    top: node.y0,
                    height: Math.max(height, 1),
                    background: typeof view.swatch === "number" ? view.fill : undefined,
                    color: typeof view.swatch === "number" ? textOn(view.fill) : undefined,
                  }}
                >
                  {height >= LABEL_HEIGHT ? (
                    <span className={styles.value}>
                      {height >= COUNT_HEIGHT ? (
                        <span className={styles.count}>{formatNumber(node.count)}</span>
                      ) : null}
                      {formatPercent(node.count / size, 0)}
                    </span>
                  ) : null}
                </a>
              );
            })}
          </div>
        ))}
        {data.waves.slice(0, -1).map((wave, w) => (
          <svg
            key={`flows-${wave.wave}`}
            className={styles.flows}
            style={{ gridColumn: 2 * w + 2 }}
            viewBox={`0 0 ${FLOW_WIDTH} ${SANKEY_HEIGHT}`}
            preserveAspectRatio="none"
            role="group"
            aria-label={`Flows from wave ${wave.wave} to wave ${wave.wave + 1}`}
          >
            {layout.links
              .filter((link) => link.fromWave === wave.wave)
              .map((link) => {
                const source = views[link.source],
                  target = views[link.target],
                  ats = [at(link.fromWave, link.source), at(link.fromWave + 1, link.target)],
                  text = `${source.label} in wave ${link.fromWave} → ${target.label} in wave ${link.fromWave + 1}: ${formatNumber(link.count)} (${pct(link.count, data.waves[w].counts[link.source])} of ${source.label})`;
                return (
                  <a
                    key={`${link.source}-${link.target}`}
                    href={hrefFor(ats)}
                      aria-label={text}
                    className={styles.flow}
                    data-kind={source.kind}
                    data-selected={isSelected(ats) ? "" : undefined}
                  >
                    <path
                      d={bandPath(link, FLOW_WIDTH)}
                      fill={source.fill}
                    >
                      <title>{text}</title>
                    </path>
                  </a>
                );
              })}
          </svg>
        ))}
      </div>
      <Disclosure summary="Show table">
        <FlowTables data={data} views={views} shown={shown} hrefFor={hrefFor} at={at} />
      </Disclosure>
    </figure>
  );
}

// The Flows view as tables: people per state and wave, the missing reasons,
// and every flow with its share of the state it leaves.
function FlowTables({
  data,
  views,
  shown,
  hrefFor,
  at,
}: {
  data: SankeyTrajectory;
  views: StateView[];
  shown: number[];
  hrefFor: (at: At[]) => string;
  at: (wave: number, state: number) => At;
}) {
  const missing = data.waves.filter((wave) => Object.keys(wave.missing).length);
  return (
    <div className={styles.tables}>
      <div className={tables.scroll}>
        <table className={tables.table}>
          <caption>People in each state, by wave ({formatNumber(data.size)} followed)</caption>
          <thead>
            <tr>
              <th scope="col">State</th>
              {data.waves.map((wave) => (
                <th key={wave.wave} scope="col">
                  Wave {wave.wave}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((i) => (
              <tr key={views[i].key}>
                <th scope="row">{views[i].label}</th>
                {data.waves.map((wave) => (
                  <td key={wave.wave}>
                    <a href={hrefFor([at(wave.wave, i)])}>
                      {formatNumber(wave.counts[i] ?? 0)}
                    </a>
                    <span className={tables.share}>
                      {data.size > 0 ? formatPercent((wave.counts[i] ?? 0) / data.size) : "–"}
                    </span>
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {missing.length ? (
        <ul className={tables.notes}>
          {missing.map((wave) => (
            <li key={wave.wave}>
              Not recorded in wave {wave.wave}:{" "}
              {Object.entries(wave.missing)
                .map(
                  ([reason, n]) =>
                    `${formatNumber(n ?? 0)} ${MISSING_REASON_LABELS[reason as keyof typeof MISSING_REASON_LABELS] ?? reason}`,
                )
                .join(", ")}
            </li>
          ))}
        </ul>
      ) : null}
      <div className={tables.scroll}>
        <table className={tables.table}>
          <caption>Flows between adjacent waves</caption>
          <thead>
            <tr>
              <th scope="col">From</th>
              <th scope="col">To</th>
              <th scope="col">People</th>
            </tr>
          </thead>
          <tbody>
            {data.flows.map(([wave, source, target, count]) => {
              const leaving = data.waves.find((w) => w.wave === wave)?.counts[source] ?? 0;
              return (
                <tr key={`${wave}-${source}-${target}`}>
                  <td>
                    W{wave} {views[source]?.label}
                  </td>
                  <td>
                    W{wave + 1} {views[target]?.label}
                  </td>
                  <td>
                    <a href={hrefFor([at(wave, source), at(wave + 1, target)])}>
                      {formatNumber(count)}
                    </a>
                    <span className={tables.share}>
                      {leaving > 0 ? formatPercent(count / leaving) : "–"}
                    </span>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}
