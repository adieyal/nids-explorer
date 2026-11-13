"use client";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useState, type MouseEvent } from "react";
import { ConceptPicker, withFilters, type FilterConcept } from "@/features/filters";
import { useNavigate } from "@/features/shell";
import { href, MISSING_REASON_LABELS, missingReasonSchema } from "@/lib/api";
import { Button, Skeleton } from "@/ui";
import {
  BarList,
  Heatmap,
  StackedBars,
  type BarRow,
  type Basis,
  type StackedState,
} from "@/ui/charts";
import { formatDecimal, formatMoney, formatNumber } from "@/ui/format";
import { chartData } from "../actions";
import type { ChartResult, Crosstab, Distribution } from "../api";
import { chartTexts, dataText, formatChart, parseChart, withCharts } from "../params";
import styles from "./Charts.module.css";

const BASES: readonly Basis[] = ["row", "col", "total"];

// One chart of the overview: `text` is its `c=` parameter. `initial` is the
// chart from the server render, which loads every chart with the page; an
// edited chart has none until the next render, so it is fetched here.
// `selection` holds the view's wave and canonical filters; `onChange` replaces
// the chart's parameter, or removes the chart when given null.
export function ChartCard({
  text,
  initial,
  concepts,
  selection,
  onChange,
}: {
  text: string;
  initial: ChartResult | undefined;
  concepts: FilterConcept[];
  selection: string;
  onChange: (text: string | null) => void;
}) {
  const spec = parseChart(text),
    // Charts that differ only in their basis share data.
    data = spec ? dataText(spec) : "",
    request = spec ? `${selection}&${data}` : "",
    navigate = useNavigate(),
    pathname = usePathname(),
    search = useSearchParams(),
    [fetched, setFetched] = useState<
      (ChartResult & { request: string }) | null
    >(null),
    [splitting, setSplitting] = useState(false);
  useEffect(() => {
    if (initial || !data) return;
    let current = true;
    chartData(selection, data).then(
      (result) => {
        if (current) setFetched({ ...result, request });
      },
      (error: unknown) => {
        if (current)
          setFetched({
            request,
            error:
              error instanceof Error ? error.message : "Could not load this chart.",
          });
      },
    );
    return () => {
      current = false;
    };
  }, [initial, request, selection, data]);
  const loaded = initial ?? (fetched?.request === request ? fetched : null),
    titles = loaded && "titles" in loaded ? loaded.titles : {},
    // The server's title (it knows automatic concepts), else the curated
    // list's, else the key.
    title = (key: string) =>
      titles[key] ??
      concepts.find((concept) => concept.key === key)?.title ??
      key;
  // The crosstab's basis links change only this chart's parameter, so they
  // rewrite the URL in place (no server render; the data is the same).
  const basis = spec?.pct ?? "row",
    basisText = (b: Basis) =>
      spec ? formatChart({ ...spec, pct: b === "row" ? null : b }) : text,
    basisHref = (b: Basis) => {
      const texts = chartTexts(search).map((value) =>
        value === text ? basisText(b) : value,
      );
      return href(pathname, withCharts(search, texts));
    };
  // Drill-downs are filter changes: they navigate in the shell's transition.
  function click(event: MouseEvent<HTMLElement>) {
    if (
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.altKey ||
      event.shiftKey ||
      !(event.target instanceof Element)
    )
      return;
    const target = event.target.closest("a")?.getAttribute("href");
    if (!target?.startsWith("/")) return;
    event.preventDefault();
    const chosen = BASES.find((b) => basisHref(b) === target);
    if (chosen) onChange(basisText(chosen));
    else navigate(target, { scroll: false });
  }
  const heading = !spec
    ? text
    : spec.by
      ? `${title(spec.concept)} by ${title(spec.by)}`
      : spec.waves
        ? `${title(spec.concept)} across waves`
        : title(spec.concept);
  return (
    <article
      className={spec?.by ? `${styles.card} ${styles.wide}` : styles.card}
      aria-label={`Chart: ${heading}`}
      aria-busy={Boolean(spec) && !loaded}
      onClick={click}
    >
      <header className={styles.cardHeader}>
        <h3>{heading}</h3>
        <div className={styles.controls}>
          {spec && !spec.by && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => onChange(formatChart({ ...spec, waves: !spec.waves }))}
            >
              {spec.waves ? "One wave" : "Across waves"}
            </Button>
          )}
          {spec && !spec.by && !spec.waves && (
            <Button size="sm" variant="ghost" onClick={() => setSplitting(true)}>
              Split by
            </Button>
          )}
          {spec?.by && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => onChange(formatChart({ ...spec, by: null, pct: null }))}
            >
              Remove split
            </Button>
          )}
          <Button
            size="sm"
            variant="ghost"
            aria-label={`Remove chart ${heading}`}
            onClick={() => onChange(null)}
          >
            ×
          </Button>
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
          “{text}” is not a chart. Charts read c=&lt;concept&gt;,
          c=&lt;concept&gt;:waves or c=&lt;concept&gt;:by=&lt;concept&gt;.
        </p>
      )}
      {spec && !loaded && <Skeleton shape="chart" />}
      {loaded && "error" in loaded && (
        <p role="alert" className={styles.error}>
          {loaded.error}
        </p>
      )}
      {loaded && "chart" in loaded && loaded.chart.kind === "distribution" && (
        <Bars chart={loaded.chart.data} name={heading} />
      )}
      {loaded && "chart" in loaded && loaded.chart.kind === "waves" && (
        <AcrossWaves
          charts={loaded.chart.data}
          order={
            concepts
              .find((concept) => concept.key === spec?.concept)
              ?.states.map((state) => state.key) ?? []
          }
        />
      )}
      {loaded && "chart" in loaded && loaded.chart.kind === "crosstab" && spec && (
        <Table
          chart={loaded.chart.data}
          rowsTitle={title(spec.concept)}
          columnsTitle={title(loaded.chart.data.by)}
          basis={basis}
          basisHref={basisHref}
        />
      )}
    </article>
  );
}

const unitLabel = (chart: { unit: string }) =>
  chart.unit === "households" ? "Households" : "People";

function valueText(chart: { kind: string }, value: number) {
  return chart.kind === "money" ? formatMoney(value) : formatDecimal(value, 1);
}

// The backend's bucket labels ("R2,000–<5,000") with the explorer's
// thousands separator, a no-break space: "R2 000–<5 000".
const groupDigits = (label: string) =>
  label.replace(/(\d),(?=\d{3}\b)/g, "$1\u00a0");

function Bars({ chart, name }: { chart: Distribution; name: string }) {
  const search = useSearchParams(),
    missingTotal = Object.values(chart.missing).reduce(
      (sum, count) => sum + (count ?? 0),
      0,
    ),
    valued =
      chart.kind === "category"
        ? chart.bars
        : chart.buckets.map((bucket) => ({
            ...bucket,
            key: bucket.label,
            label: groupDigits(bucket.label),
          })),
    rows: BarRow[] = [
      ...valued.map((row) => ({
        key: row.key,
        label: row.label,
        count: row.count,
        share: (row.percent ?? 0) / 100,
        href: href("/", withFilters(search, row.filters)),
      })),
      // Missing values by reason, below the rule, as shares of everyone.
      ...missingReasonSchema.options.flatMap((reason) => {
        const count = chart.missing[reason];
        if (!count) return [];
        const label = MISSING_REASON_LABELS[reason];
        return [
          {
            key: `missing-${reason}`,
            label: label.charAt(0).toUpperCase() + label.slice(1),
            count,
            share: count / (chart.total + missingTotal),
            missing: reason === "no_record" ? ("no_record" as const) : ("code" as const),
          },
        ];
      }),
    ];
  return (
    <>
      <p className={styles.note}>
        {unitLabel(chart)}
        {chart.kind !== "category" && chart.median !== null && (
          <> · median {valueText(chart, chart.median)}</>
        )}
      </p>
      <BarList rows={rows} total={chart.total} caption={name} />
    </>
  );
}

// The concept in each wave: 100 % stacked bars of its states, or the median
// and interquartile range of a number on a shared axis.
// `order` is the concept's state keys in catalogue order, when it is curated.
function AcrossWaves({
  charts,
  order,
}: {
  charts: Distribution[];
  order: readonly string[];
}) {
  const first = charts[0];
  if (!first) return null;
  if (first.kind === "category") {
    const states: StackedState[] = [];
    for (const chart of charts)
      if (chart.kind === "category")
        for (const bar of chart.bars)
          if (!states.some((state) => state.key === bar.key))
            states.push({ key: bar.key, label: bar.label, slot: 1 });
    // Catalogue order where known; unknown states keep the order they came in.
    const rank = (key: string) => {
      const position = order.indexOf(key);
      return position < 0 ? order.length : position;
    };
    states.sort((a, b) => rank(a.key) - rank(b.key));
    // States keep their slot by state order; past eight, the rest fold into
    // the eighth, "Other".
    const folded = states.length > 8,
      shown = folded ? states.slice(0, 7) : states,
      legend = [
        ...shown.map((state, index) => ({ ...state, slot: (index + 1) as StackedState["slot"] })),
        ...(folded ? [{ key: "other", label: "Other", slot: 8 as const }] : []),
      ],
      keyOf = (key: string) => (shown.some((state) => state.key === key) ? key : "other");
    return (
      <>
        <p className={styles.note}>
          Share of {unitLabel(first).toLowerCase()} with a value in each wave
        </p>
        <StackedBars
          states={legend}
          rows={charts.map((chart, index) => {
            const segments = new Map<string, { key: string; label: string; count: number }>();
            if (chart.kind === "category")
              for (const bar of chart.bars) {
                const key = keyOf(bar.key),
                  known = segments.get(key);
                segments.set(key, {
                  key,
                  label: key === "other" ? "Other" : bar.label,
                  count: (known?.count ?? 0) + bar.count,
                });
              }
            return { label: `W${index + 1}`, segments: [...segments.values()] };
          })}
        />
      </>
    );
  }
  return <MedianRanges charts={charts} />;
}

// Rounds the axis outwards to a step of 1, 2 or 5 times a power of ten.
function niceStep(span: number) {
  const raw = span / 2,
    power = 10 ** Math.floor(Math.log10(raw || 1)),
    unit = raw / power;
  return (unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 5 ? 5 : 10) * power;
}

function MedianRanges({ charts }: { charts: Distribution[] }) {
  const first = charts[0]!,
    numbers = charts.flatMap((chart) =>
      chart.kind !== "category" && chart.quartiles ? chart.quartiles : [],
    ),
    lowest = Math.min(...numbers),
    highest = Math.max(...numbers),
    step = niceStep(highest - lowest),
    start = numbers.length ? Math.floor(lowest / step) * step : 0,
    end = numbers.length ? Math.max(start + step, Math.ceil(highest / step) * step) : 1,
    at = (value: number) => ((value - start) / (end - start)) * 100,
    ticks = Array.from(
      { length: Math.round((end - start) / step) + 1 },
      (_, index) => start + index * step,
    );
  return (
    <figure className={styles.ranges}>
      <p className={styles.note}>
        Median and interquartile range of {unitLabel(first).toLowerCase()} with a
        value
      </p>
      <div role="table" aria-label="Median and interquartile range by wave">
        <div role="row" className={styles.rangeHead}>
          <span role="columnheader">Wave</span>
          <span role="columnheader" className={styles.axis} aria-hidden="true">
            {ticks.map((tick) => (
              <span key={tick} style={{ left: `${at(tick)}%` }}>
                {valueText(first, tick)}
              </span>
            ))}
          </span>
          <span role="columnheader" className={styles.rangeValue}>
            Median, IQR
          </span>
        </div>
        {charts.map((chart, index) => {
          const quartiles = chart.kind !== "category" ? chart.quartiles : null,
            middle = chart.kind !== "category" ? chart.median : null;
          return (
            <div role="row" key={index} className={styles.rangeRow}>
              <span role="rowheader">W{index + 1}</span>
              <span role="cell" className={styles.track} aria-hidden="true">
                {quartiles && middle !== null ? (
                  <>
                    <span
                      className={styles.iqr}
                      style={{
                        left: `${at(quartiles[0])}%`,
                        width: `${Math.max(at(quartiles[1]) - at(quartiles[0]), 0.5)}%`,
                        background: `var(--wave-${index + 1})`,
                      }}
                    />
                    <span className={styles.median} style={{ left: `${at(middle)}%` }} />
                  </>
                ) : null}
              </span>
              <span role="cell" className={styles.rangeValue}>
                {quartiles && middle !== null ? (
                  <>
                    {valueText(chart, middle)}
                    <small>
                      {valueText(chart, quartiles[0])}–{valueText(chart, quartiles[1])}
                      {" · "}n {formatNumber(chart.total)}
                    </small>
                  </>
                ) : (
                  "No values"
                )}
              </span>
            </div>
          );
        })}
      </div>
    </figure>
  );
}

function Table({
  chart,
  rowsTitle,
  columnsTitle,
  basis,
  basisHref,
}: {
  chart: Crosstab;
  rowsTitle: string;
  columnsTitle: string;
  basis: Basis;
  basisHref: (b: Basis) => string;
}) {
  const search = useSearchParams();
  return (
    <>
      <p className={styles.note}>
        {formatNumber(chart.total)} {chart.unit} with both values ·{" "}
        {formatNumber(chart.missing)} missing either
      </p>
      <Heatmap
        rowLabel={rowsTitle}
        colLabel={columnsTitle}
        rows={chart.rows.map((row) => row.label)}
        cols={chart.columns.map((column) => column.label)}
        cells={chart.cells.map((row) => row.map((cell) => cell.count))}
        basis={basis}
        basisHref={basisHref}
        cellHref={(r, c) =>
          href("/", withFilters(search, chart.cells[r]?.[c]?.filters ?? []))
        }
      />
    </>
  );
}
