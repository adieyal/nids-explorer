import { Disclosure } from "../Disclosure";
import { formatNumber, formatPercent } from "../format";
import { Legend } from "./Legend";
import { MISSING, DECEASED, slotColour, swatchVar, textOn, type Swatch } from "./palette";
import styles from "./StackedBars.module.css";

export type StackedRow = {
  label: string;
  segments: { key: string; label: string; count: number }[];
};
export type StackedState = { key: string; label: string; slot: Swatch };

// Segments of this share or more carry a direct label.
const LABEL_SHARE = 0.08;
// Below this share the label is dropped when the chart is narrow.
const ROOMY_SHARE = 0.15;

// Each row a 100 % stacked bar: across-wave charts (rows W1–W4) and
// transitions. Segments follow the state order and keep their state's slot.
// The legend is always present; "Show table" holds the counts.
export function StackedBars({
  rows,
  states,
}: {
  rows: StackedRow[];
  states: StackedState[];
  percent?: true;
}) {
  const totals = rows.map((row) =>
    row.segments.reduce((sum, segment) => sum + segment.count, 0),
  );
  const countOf = (row: StackedRow, key: string) =>
    row.segments.find((segment) => segment.key === key)?.count ?? 0;

  return (
    <figure className={styles.stacked}>
      <div className={styles.rows} aria-hidden="true">
        {rows.map((row, index) => {
          const total = totals[index];
          return (
            <div key={row.label} className={styles.row}>
              <span className={styles.rowLabel}>{row.label}</span>
              <span className={styles.bar}>
                {total === 0 ? (
                  <span className={styles.none}>No records</span>
                ) : (
                  states.map((state) => {
                    const count = countOf(row, state.key),
                      share = count / total;
                    if (count === 0) return null;
                    const fill =
                      state.slot === "missing"
                        ? MISSING
                        : state.slot === "deceased"
                          ? DECEASED
                          : slotColour(state.slot);
                    return (
                      <span
                        key={state.key}
                        className={styles.segment}
                        data-swatch={typeof state.slot === "number" ? "slot" : state.slot}
                        data-roomy={share >= ROOMY_SHARE ? "" : undefined}
                        title={`${row.label}, ${state.label}: ${formatNumber(count)} (${formatPercent(share)})`}
                        style={{
                          flexGrow: count,
                          background:
                            typeof state.slot === "number"
                              ? swatchVar(state.slot)
                              : undefined,
                          color: textOn(fill),
                        }}
                      >
                        {share >= LABEL_SHARE ? (
                          <span className={styles.value}>
                            {formatPercent(share, 0)}
                          </span>
                        ) : null}
                      </span>
                    );
                  })
                )}
              </span>
            </div>
          );
        })}
      </div>
      <Legend items={states.map(({ label, slot }) => ({ label, slot }))} />
      <Disclosure summary="Show table">
        <div className={styles.tableScroll}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">
                  <span className={styles.srOnly}>Row</span>
                </th>
                {states.map((state) => (
                  <th key={state.key} scope="col">
                    {state.label}
                  </th>
                ))}
                <th scope="col">Total</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={row.label}>
                  <th scope="row">{row.label}</th>
                  {states.map((state) => {
                    const count = countOf(row, state.key);
                    return (
                      <td key={state.key}>
                        {formatNumber(count)}
                        {totals[index] > 0 ? (
                          <span className={styles.share}>
                            {formatPercent(count / totals[index])}
                          </span>
                        ) : null}
                      </td>
                    );
                  })}
                  <td>{formatNumber(totals[index])}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Disclosure>
    </figure>
  );
}
