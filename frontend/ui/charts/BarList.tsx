import Link from "next/link";
import type { CSSProperties } from "react";
import { LOW_N, formatEstimate, formatNumber, formatPercent } from "../format";
import { swatchVar, type Slot } from "./palette";
import styles from "./BarList.module.css";

export type BarRow = {
  key: string;
  label: string;
  count: number;
  // Weighted (`unit` on the list): the unweighted units behind `count`. Absent
  // is shown as absent.
  n?: number;
  // Share of `total`, 0..1.
  share: number;
  href?: string;
  missing?: "no_record" | "code";
};

// One categorical or binned distribution as horizontal bars. Bars are scaled
// to the largest valued row, not to 100 %. Missing rows sit below a rule as hatched
// (no record) or solid (missing code) neutral bars. The list has table roles, so
// it is its own table view. `total` is the number of people with a value: the
// base of each share.
// With `unit` the counts are weighted estimates of that unit ("people"):
// shown as "≈11 200 000", with each row's unweighted `n` in its accessible
// label, and a value over fewer than LOW_N units is set in italics and says
// "low n" (docs/design/phase7.md §2.6). `totalN` is the unweighted `total`.
export function BarList({
  rows,
  total,
  totalN,
  unit,
  colour = "accent",
  maxRows = 8,
  caption,
}: {
  rows: BarRow[];
  total: number;
  totalN?: number;
  unit?: string;
  colour?: "accent" | Slot;
  maxRows?: number;
  // Accessible name for the table; the visible caption line is generated.
  caption?: string;
}) {
  const valued = rows.filter((row) => !row.missing),
    missing = rows.filter((row) => row.missing),
    missingCount = missing.reduce((sum, row) => sum + row.count, 0),
    // Valued bars scale to the largest valued row, so a large missing count
    // never shrinks them; missing rows share the scale, clamped at full width.
    largest = Math.max(0, ...valued.map((row) => row.count)),
    shown = valued.slice(0, maxRows),
    hidden = valued.slice(maxRows);
  // The count track is sized to the longest count.
  const figure = (count: number) => (unit ? formatEstimate(count) : formatNumber(count));
  const countChars = Math.max(1, ...rows.map((row) => figure(row.count).length)),
    vars = {
      "--bar-fill": colour === "accent" ? "var(--accent)" : swatchVar(colour),
      "--count-width": `${countChars + 0.5}ch`,
    } as CSSProperties;
  const summary =
    `${figure(total)} with a value` +
    (unit && totalN !== undefined ? ` (n = ${formatNumber(totalN)})` : "") +
    (missing.length ? ` · ${figure(missingCount)} missing` : "");

  // Grid rows with table roles: the label track is minmax(9rem, 40%), which a
  // <table> can't express, and the fixed numeric tracks keep every bar on the
  // same scale across the visible, collapsed and missing groups.
  const table = (list: BarRow[], name?: string) => (
    <div role="table" aria-label={name} className={styles.table}>
      {list.map((row) => {
        const width = largest > 0 ? Math.min(100, (row.count / largest) * 100) : 0,
          low = unit !== undefined && row.n !== undefined && row.n < LOW_N,
          // Weighted: the share first, then the estimate and its sample.
          detail =
            `${formatPercent(row.share)} · ${figure(row.count)} ${unit}` +
            (row.n === undefined ? "" : ` · n = ${formatNumber(row.n)}`) +
            (low ? " · low n" : ""),
          exact = unit
            ? `${row.label}: ${detail}`
            : `${row.label}: ${formatNumber(row.count)} (${formatPercent(row.share)})`;
        return (
          <div role="row" key={row.key} className={styles.row} title={exact}>
            <span role="rowheader" className={styles.label}>
              {row.href ? (
                <Link
                  href={row.href}
                  className={styles.link}
                  // Each row is a distinct filtered view.
                  prefetch={false}
                >
                  {row.label}
                </Link>
              ) : (
                row.label
              )}
            </span>
            <span role="cell" className={styles.barCell} aria-hidden="true">
              {width > 0 ? (
                <span
                  className={styles.bar}
                  data-missing={row.missing}
                  style={{ width: `${width}%` }}
                />
              ) : null}
            </span>
            <span
              role="cell"
              className={styles.count}
              aria-label={unit ? detail : undefined}
            >
              {low ? <em>{figure(row.count)}</em> : figure(row.count)}
            </span>
            <span role="cell" className={styles.share}>
              {formatPercent(row.share)}
            </span>
          </div>
        );
      })}
    </div>
  );

  return (
    <figure className={styles.barList} style={vars}>
      {valued.length ? (
        table(shown, caption)
      ) : (
        <p className={styles.empty}>No values recorded.</p>
      )}
      {hidden.length ? (
        <details className={styles.more}>
          <summary className={styles.moreSummary}>
            <span className={styles.closed}>Show all {valued.length}</span>
            <span className={styles.opened}>Show fewer</span>
          </summary>
          {table(hidden, caption ? `${caption}, more rows` : undefined)}
        </details>
      ) : null}
      {missing.length ? (
        <div className={styles.missing}>
          {table(missing, caption ? `${caption}, missing` : undefined)}
        </div>
      ) : null}
      <figcaption className={styles.caption}>{summary}</figcaption>
    </figure>
  );
}
