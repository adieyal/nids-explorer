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

// The person timeline grid: one row per concept, one column per wave, the
// current wave marked. A table, so it is its own table view; the label column
// is sticky and the grid scrolls inside its container on narrow screens.
export function WaveGrid({
  rows,
  current,
}: {
  rows: WaveGridRow[];
  current?: Wave;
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
                Wave {w}
                {w === current ? <span className={styles.srOnly}> (current)</span> : null}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key}>
              <th scope="row" className={styles.label}>
                <span className={styles.labelText}>{row.label}</span>
                {row.spark ? (
                  <Sparkline values={row.spark} highlight={current} width={56} height={16} />
                ) : null}
              </th>
              {WAVES.map((w) => (
                <td
                  key={w}
                  className={styles.cell}
                  data-current={w === current ? "" : undefined}
                >
                  {row.cells[w]}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
