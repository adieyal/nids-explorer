import type { ReactNode } from "react";
import { WAVES, type Wave } from "../WaveSwitcher";
import { Sparkline } from "./Sparkline";
import styles from "./WaveGrid.module.css";

export type WaveGridRow = {
  key: string;
  label: ReactNode;
  cells: Record<Wave, ReactNode>;
  // One value per wave, drawn beside the label.
  spark?: (number | null)[];
};

// A wave with no values to show: one cell down the whole column, hatched in
// the neutral missing or deceased style, never a hue.
export type WaveGridGap = { label: ReactNode; swatch: "missing" | "deceased" };

// The person timeline grid: one row per concept, one column per wave, the
// current wave marked. A table, so it is its own table view; the label column
// is sticky and the grid scrolls inside its container on narrow screens.
// `heads` replaces a column's "Wave n" heading, `gaps` merges a column into
// one cell, and `selected` marks the row with that key.
export function WaveGrid({
  rows,
  current,
  heads,
  gaps = {},
  selected,
}: {
  rows: WaveGridRow[];
  current?: Wave;
  heads?: Record<Wave, ReactNode>;
  gaps?: Partial<Record<Wave, WaveGridGap>>;
  selected?: string;
}) {
  return (
    <div className={styles.scroll}>
      <table className={styles.grid}>
        <colgroup>
          <col className={styles.labelCol} />
          {WAVES.map((w) => (
            <col key={w} />
          ))}
        </colgroup>
        <thead>
          <tr>
            <th scope="col" className={styles.corner}>
              <span className={styles.srOnly}>Concept</span>
            </th>
            {WAVES.map((w) => (
              <th
                key={w}
                scope="col"
                className={styles.waveHead}
                data-current={w === current ? "" : undefined}
                style={{ "--wave": `var(--wave-${w})` } as React.CSSProperties}
              >
                {heads ? heads[w] : `Wave ${w}`}
                {w === current ? <span className={styles.srOnly}> (current)</span> : null}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, index) => (
            <tr
              key={row.key}
              className={styles.row}
              data-selected={row.key === selected ? "" : undefined}
            >
              <th scope="row" className={styles.label}>
                <span className={styles.labelText}>{row.label}</span>
                {row.spark ? (
                  <Sparkline values={row.spark} highlight={current} width={56} height={16} />
                ) : null}
              </th>
              {WAVES.map((w) => {
                const gap = gaps[w];
                if (gap)
                  return index === 0 ? (
                    <td
                      key={w}
                      rowSpan={rows.length}
                      className={styles.gap}
                      data-swatch={gap.swatch}
                    >
                      <span className={styles.gapLabel}>{gap.label}</span>
                    </td>
                  ) : null;
                return (
                  <td
                    key={w}
                    className={styles.cell}
                    data-current={w === current ? "" : undefined}
                  >
                    {row.cells[w]}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
