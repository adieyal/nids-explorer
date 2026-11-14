import type { CSSProperties } from "react";
import { Disclosure, Panel, formatNumber, formatPercent } from "@/ui";
import { formatDecimal } from "@/ui/format";
import type { Attrition, BaselineComparison } from "../api";
import styles from "./Attrition.module.css";

const UNITS = { person: "people", household: "households" } as const;

// The API sends rates as percent, 0–100.
const percent = (rate: number) => formatPercent(rate / 100);
const median = (value: number | null) => (value === null ? "none" : formatDecimal(value, 1));

// "Who drops out": for each baseline concept, the attrition rate of each
// baseline state or band, with the overall rate as a reference line. Each
// concept's counts are in its "Show table". `titles` maps concept keys to
// titles.
export function WhoDropsOut({
  data,
  titles,
}: {
  data: Attrition;
  titles: ReadonlyMap<string, string>;
}) {
  return (
    <>
      {data.comparisons.map((comparison) => {
        const title = titles.get(comparison.concept);
        if (title === undefined)
          throw new Error(`The catalogue has no concept ${comparison.concept}.`);
        return (
          <Panel key={comparison.concept} title={title}>
            <Comparison comparison={comparison} overall={data.rate} at={data.at} />
          </Panel>
        );
      })}
    </>
  );
}

function Comparison({
  comparison,
  overall,
  at,
}: {
  comparison: BaselineComparison;
  overall: number | null;
  at: number;
}) {
  const unit = UNITS[comparison.unit],
    rates = comparison.rows.flatMap((row) => (row.rate === null ? [] : [row.rate])),
    // The bars share one scale, so the longest bar or the reference line fills
    // the track.
    scale = Math.max(...rates, overall ?? 0),
    position = (rate: number) => `${scale > 0 ? (rate / scale) * 100 : 0}%`,
    [retainedMissing, attritedMissing] = comparison.missing;
  return (
    <div className={styles.body}>
      {comparison.rows.length ? (
        <div className={styles.rates} aria-hidden="true">
          {comparison.rows.map((row) => (
            <div key={row.key} className={styles.rate}>
              <span className={styles.rateLabel}>{row.label}</span>
              <span
                className={styles.track}
                style={
                  overall !== null
                    ? ({ "--overall": position(overall) } as CSSProperties)
                    : undefined
                }
              >
                {row.rate !== null ? (
                  <span className={styles.fill} style={{ width: position(row.rate) }} />
                ) : null}
              </span>
              <span className={styles.rateValue}>
                {row.rate !== null ? percent(row.rate) : "no one"}
              </span>
            </div>
          ))}
        </div>
      ) : (
        <p className={styles.caption}>No baseline values are recorded for this concept.</p>
      )}
      <p className={styles.caption}>
        Attrition rate in wave {at}: attrited of retained plus attrited, by baseline value
        {overall !== null ? `. The line marks the overall rate, ${percent(overall)}` : ""}.
        {" "}
        Missing at baseline: {formatNumber(retainedMissing)} retained and{" "}
        {formatNumber(attritedMissing)} attrited {unit}.
        {comparison.medians
          ? ` Median at baseline: ${median(comparison.medians[0])} retained, ${median(comparison.medians[1])} attrited.`
          : ""}
      </p>
      <Disclosure summary="Show table">
        <div className={styles.scroll}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">Baseline value</th>
                <th scope="col">Retained</th>
                <th scope="col">Attrited</th>
                <th scope="col">Rate</th>
                <th scope="col">n</th>
              </tr>
            </thead>
            <tbody>
              {comparison.rows.map((row) => (
                <tr key={row.key}>
                  <th scope="row">{row.label}</th>
                  <td data-numeric="">{formatNumber(row.retained)}</td>
                  <td data-numeric="">{formatNumber(row.attrited)}</td>
                  <td data-numeric="">{row.rate !== null ? percent(row.rate) : "no one"}</td>
                  <td data-numeric="">{formatNumber(row.retained + row.attrited)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Disclosure>
    </div>
  );
}
