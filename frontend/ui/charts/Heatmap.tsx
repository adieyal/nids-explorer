import Link from "next/link";
import { SegmentedControl } from "../SegmentedControl";
import { formatNumber, formatPercent } from "../format";
import { SEQUENTIAL } from "./palette";
import styles from "./Heatmap.module.css";

export type Basis = "row" | "col" | "total";

const BASIS_LABELS: Record<Basis, string> = {
  row: "Row %",
  col: "Column %",
  total: "Total %",
};
const BASIS_CAPTIONS: Record<Basis, string> = {
  row: "Percent of each row",
  col: "Percent of each column",
  total: "Percent of all",
};

// A crosstab as a heatmap table: the sequential ramp on the chosen percentage
// basis, the count and % in each cell, muted totals, a sticky first column and
// horizontal scroll inside its container, never the page. The basis is a link
// (basisHref), so the URL holds it. With cellHref each cell is a link, for
// example to the people it counts; cells are many, so they don't prefetch.
export function Heatmap({
  rowLabel,
  colLabel,
  rows,
  cols,
  cells,
  basis,
  basisHref,
  cellHref,
}: {
  rowLabel: string;
  colLabel: string;
  rows: string[];
  cols: string[];
  cells: number[][];
  basis: Basis;
  basisHref: (b: Basis) => string;
  // A drill-down link for a cell (row r, column c), if cells link anywhere.
  cellHref?: (r: number, c: number) => string;
}) {
  const rowTotals = cells.map((row) => row.reduce((sum, n) => sum + n, 0)),
    colTotals = cols.map((_, c) =>
      cells.reduce((sum, row) => sum + (row[c] ?? 0), 0),
    ),
    grand = rowTotals.reduce((sum, n) => sum + n, 0);
  const shareOf = (r: number, c: number) => {
    const base =
      basis === "row" ? rowTotals[r] : basis === "col" ? colTotals[c] : grand;
    return base > 0 ? (cells[r]?.[c] ?? 0) / base : 0;
  };
  // The ramp spans 0 to the largest share, so it uses all six steps.
  let largest = 0;
  rows.forEach((_, r) =>
    cols.forEach((__, c) => (largest = Math.max(largest, shareOf(r, c)))),
  );
  const step = (share: number) =>
    share <= 0 || largest <= 0
      ? -1
      : Math.min(SEQUENTIAL.length - 1, Math.floor((share / largest) * SEQUENTIAL.length));

  return (
    <figure className={styles.heatmap}>
      <div className={styles.toolbar}>
        <SegmentedControl
          name="pct"
          label="Percentage basis"
          value={basis}
          options={(Object.keys(BASIS_LABELS) as Basis[]).map((b) => ({
            value: b,
            label: BASIS_LABELS[b],
            href: basisHref(b),
          }))}
        />
      </div>
      <div className={styles.scroll} tabIndex={0} role="region" aria-label={`${rowLabel} by ${colLabel}`}>
        <table className={styles.table}>
          <caption className={styles.caption}>
            {rowLabel} by {colLabel}. {BASIS_CAPTIONS[basis]}.
          </caption>
          <thead>
            <tr>
              <th scope="col" className={styles.corner}>
                {rowLabel}
                <span className={styles.cornerCol}>{colLabel} →</span>
              </th>
              {cols.map((col) => (
                <th key={col} scope="col" className={styles.colHead}>
                  {col}
                </th>
              ))}
              <th scope="col" className={`${styles.colHead} ${styles.total}`}>
                Total
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((row, r) => (
              <tr key={row}>
                <th scope="row" className={styles.rowHead}>
                  {row}
                </th>
                {cols.map((col, c) => {
                  const count = cells[r]?.[c] ?? 0,
                    share = shareOf(r, c),
                    s = step(share);
                  return (
                    <td
                      key={col}
                      className={styles.cell}
                      data-step={s}
                      style={s >= 0 ? { background: `var(--seq-${s + 1})` } : undefined}
                      title={`${row} × ${col}: ${formatNumber(count)} (${formatPercent(share)} of ${basis === "total" ? "all" : basis === "row" ? "row" : "column"})`}
                    >
                      {cellHref ? (
                        <Link
                          href={cellHref(r, c)}
                          className={styles.cellLink}
                          // Each cell is a distinct filtered view.
                          prefetch={false}
                        >
                          <span className={styles.count}>{formatNumber(count)}</span>
                          <span className={styles.share}>{formatPercent(share)}</span>
                        </Link>
                      ) : (
                        <>
                          <span className={styles.count}>{formatNumber(count)}</span>
                          <span className={styles.share}>{formatPercent(share)}</span>
                        </>
                      )}
                    </td>
                  );
                })}
                <td className={`${styles.cell} ${styles.total}`}>
                  <span className={styles.count}>{formatNumber(rowTotals[r])}</span>
                  {basis !== "row" ? (
                    <span className={styles.share}>
                      {formatPercent(grand > 0 ? rowTotals[r] / grand : 0)}
                    </span>
                  ) : null}
                </td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row" className={`${styles.rowHead} ${styles.total}`}>
                Total
              </th>
              {colTotals.map((n, c) => (
                <td key={cols[c]} className={`${styles.cell} ${styles.total}`}>
                  <span className={styles.count}>{formatNumber(n)}</span>
                  {basis !== "col" ? (
                    <span className={styles.share}>
                      {formatPercent(grand > 0 ? n / grand : 0)}
                    </span>
                  ) : null}
                </td>
              ))}
              <td className={`${styles.cell} ${styles.total}`}>
                <span className={styles.count}>{formatNumber(grand)}</span>
              </td>
            </tr>
          </tfoot>
        </table>
      </div>
    </figure>
  );
}
