"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { ConceptPicker, withFilters, type FilterConcept } from "@/features/filters";
import { href, MISSING_REASON_LABELS, missingReasonSchema } from "@/lib/api";
import { number } from "@/ui/format";
import { fetchChart, type ChartData, type Crosstab, type Distribution } from "../api";
import { formatChart, parseChart } from "../params";
import styles from "./Charts.module.css";

const share = new Intl.NumberFormat("en-ZA", {
  style: "percent",
  maximumFractionDigits: 1,
});

const percentText = (percent: number | null) =>
  percent === null ? "–" : share.format(percent / 100);

type Loaded =
  | { request: string; chart: ChartData }
  | { request: string; error: string };

// One chart of the overview: `text` is its `c=` parameter. `selection` holds
// the view's wave and canonical filters; `onChange` replaces the chart's
// parameter, or removes the chart when given null.
export function ChartCard({
  text,
  concepts,
  selection,
  onChange,
}: {
  text: string;
  concepts: FilterConcept[];
  selection: string;
  onChange: (text: string | null) => void;
}) {
  const spec = parseChart(text),
    request = spec ? `${selection}&${formatChart(spec)}` : "",
    [loaded, setLoaded] = useState<Loaded | null>(null),
    [splitting, setSplitting] = useState(false),
    title = (key: string) =>
      concepts.find((concept) => concept.key === key)?.title ?? key;
  useEffect(() => {
    const chart = parseChart(text);
    if (!chart) return;
    const controller = new AbortController();
    fetchChart(new URLSearchParams(selection), chart, controller.signal).then(
      (result) => setLoaded({ request, chart: result }),
      (error: unknown) => {
        if (controller.signal.aborted) return;
        setLoaded({
          request,
          error: error instanceof Error ? error.message : "Could not load this chart.",
        });
      },
    );
    return () => controller.abort();
  }, [request, selection, text]);
  const heading = spec ? title(spec.concept) : text;
  return (
    <section
      className={spec?.by ? `${styles.card} ${styles.wide}` : styles.card}
      aria-label={`Chart: ${heading}${spec?.by ? ` by ${title(spec.by)}` : ""}`}
      aria-busy={Boolean(spec) && loaded?.request !== request}
    >
      <header className={styles.cardHeader}>
        <div>
          <h3>{heading}</h3>
          {spec?.by && <p className={styles.split}>split by {title(spec.by)}</p>}
        </div>
        <div className={styles.controls}>
          {spec && !spec.by && (
            <button type="button" onClick={() => setSplitting(true)}>
              Split by
            </button>
          )}
          {spec?.by && (
            <button
              type="button"
              onClick={() => onChange(formatChart({ ...spec, by: null }))}
            >
              Remove split
            </button>
          )}
          <button
            type="button"
            className={styles.remove}
            aria-label={`Remove chart ${heading}`}
            onClick={() => onChange(null)}
          >
            ×
          </button>
        </div>
      </header>
      {splitting && spec && (
        <ConceptPicker
          concepts={concepts}
          accepts={(concept) => concept.key !== spec.concept}
          onPick={(key) => {
            setSplitting(false);
            onChange(formatChart({ ...spec, by: key }));
          }}
          onCancel={() => setSplitting(false)}
        />
      )}
      {!spec && (
        <p role="alert" className={styles.error}>
          “{text}” is not a chart; charts read c=&lt;concept&gt; or
          c=&lt;concept&gt;:by=&lt;concept&gt;.
        </p>
      )}
      {spec && !loaded && <p className={styles.note}>Loading…</p>}
      {loaded && "error" in loaded && (
        <p role="alert" className={styles.error}>
          {loaded.error}
        </p>
      )}
      {loaded && "chart" in loaded && loaded.chart.kind === "distribution" && (
        <Bars chart={loaded.chart.data} />
      )}
      {loaded && "chart" in loaded && loaded.chart.kind === "crosstab" && spec && (
        <Table
          chart={loaded.chart.data}
          rowsTitle={title(spec.concept)}
          columnsTitle={title(loaded.chart.data.by)}
        />
      )}
    </section>
  );
}

function missingText(missing: Distribution["missing"]) {
  let total = 0;
  const reasons = missingReasonSchema.options.flatMap((reason) => {
    const count = missing[reason];
    if (!count) return [];
    total += count;
    return [`${MISSING_REASON_LABELS[reason]} ${number(count)}`];
  });
  return total
    ? `${number(total)} missing (${reasons.join(", ")})`
    : "none missing";
}

function Bars({ chart }: { chart: Distribution }) {
  const search = useSearchParams(),
    rows =
      chart.kind === "category"
        ? chart.bars
        : chart.buckets.map((bucket) => ({ ...bucket, key: bucket.label }));
  return (
    <>
      <p className={styles.note}>
        {number(chart.total)} {chart.unit} with a value · {missingText(chart.missing)}
        {chart.kind !== "category" && chart.median !== null && (
          <>
            {" "}
            · median {chart.kind === "money" ? "R" : ""}
            {chart.median.toLocaleString("en-ZA", { maximumFractionDigits: 1 })}
          </>
        )}
      </p>
      {!rows.length && <p className={styles.note}>No values to chart.</p>}
      {rows.map((row) => (
        <Link
          prefetch={false}
          scroll={false}
          className={styles.bar}
          key={row.key}
          href={href("/", withFilters(search, row.filters))}
        >
          <span>{row.label}</span>
          <span className={styles.track}>
            <i style={{ width: `${row.percent ?? 0}%` }} />
          </span>
          <strong>{number(row.count)}</strong>
          <small>{percentText(row.percent)}</small>
        </Link>
      ))}
    </>
  );
}

function Table({
  chart,
  rowsTitle,
  columnsTitle,
}: {
  chart: Crosstab;
  rowsTitle: string;
  columnsTitle: string;
}) {
  const search = useSearchParams();
  return (
    <>
      <p className={styles.note}>
        {number(chart.total)} {chart.unit} with both values · {number(chart.missing)}{" "}
        missing either · row percentages
      </p>
      <div className={styles.tableWrap}>
        <table className={styles.table}>
          <thead>
            <tr>
              <th scope="col">
                {rowsTitle} \ {columnsTitle}
              </th>
              {chart.columns.map((column) => (
                <th scope="col" key={column.key}>
                  {column.label}
                </th>
              ))}
              <th scope="col">Total</th>
            </tr>
          </thead>
          <tbody>
            {chart.rows.map((row, rowIndex) => (
              <tr key={row.key}>
                <th scope="row">{row.label}</th>
                {(chart.cells[rowIndex] ?? []).map((cell, columnIndex) => (
                  <td
                    key={chart.columns[columnIndex]?.key ?? columnIndex}
                    style={{
                      background: `color-mix(in srgb, var(--accent) ${Math.round((cell.row_percent ?? 0) * 0.3)}%, transparent)`,
                    }}
                  >
                    <Link
                      prefetch={false}
                      scroll={false}
                      href={href("/", withFilters(search, cell.filters))}
                    >
                      <strong>{number(cell.count)}</strong>
                      <small>{percentText(cell.row_percent)}</small>
                    </Link>
                  </td>
                ))}
                <td>{number(chart.row_totals[rowIndex])}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">Total</th>
              {chart.column_totals.map((total, index) => (
                <td key={chart.columns[index]?.key ?? index}>{number(total)}</td>
              ))}
              <td>{number(chart.total)}</td>
            </tr>
          </tfoot>
        </table>
      </div>
    </>
  );
}
