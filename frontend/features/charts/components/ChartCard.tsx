"use client";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useState, type MouseEvent } from "react";
import { ConceptPicker, withFilters, type FilterConcept } from "@/features/filters";
import { useNavigate } from "@/features/shell";
import { WeightingNote, acrossWavesNote } from "@/features/weights";
import {
  href,
  MISSING_REASON_LABELS,
  missingReasonSchema,
  type CohortRef,
} from "@/lib/api";
import { Button, Skeleton } from "@/ui";
import {
  BarList,
  Heatmap,
  StackedBars,
  type BarRow,
  type Basis,
  type StackedState,
} from "@/ui/charts";
import {
  LOW_N,
  formatBucketLabel,
  formatConceptNumber,
  formatEstimate,
  formatMoney,
  formatNumber,
} from "@/ui/format";
import { chartData } from "../actions";
import type { ChartData, ChartResult, Crosstab, Distribution } from "../api";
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
      key,
    unitOf = (key: string) => concepts.find((concept) => concept.key === key)?.unit;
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
  // A compared single-wave chart shows two sides, so it takes the whole row.
  const chart = loaded && "chart" in loaded ? loaded.chart : null,
    wide = Boolean(spec?.by) || (chart?.kind === "distribution" && Boolean(chart.data.compare));
  const heading = !spec
    ? text
    : spec.by
      ? `${title(spec.concept)} by ${title(spec.by)}`
      : spec.waves
        ? `${title(spec.concept)} across waves`
        : title(spec.concept);
  return (
    <article
      className={wide ? `${styles.card} ${styles.wide}` : styles.card}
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
      {loaded && "chart" in loaded && <ChartWeighting chart={loaded.chart} />}
      {loaded && "chart" in loaded && loaded.chart.kind === "distribution" && (
        <Bars chart={loaded.chart.data} name={heading} unit={unitOf(loaded.chart.data.concept)} />
      )}
      {loaded && "chart" in loaded && loaded.chart.kind === "waves" && (
        <AcrossWaves
          charts={loaded.chart.data}
          unit={unitOf(loaded.chart.data[0]?.concept ?? "")}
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

// How a weighted chart was weighted; nothing for an unweighted one, or one the
// API did not say how it weighted.
function ChartWeighting({ chart }: { chart: ChartData }) {
  if (chart.kind === "waves") {
    const note = acrossWavesNote(chart.data.map((wave) => wave.weighting));
    return note ? <p className={styles.note}>{note}</p> : null;
  }
  return chart.data.weighting ? (
    <WeightingNote weighting={chart.data.weighting} className={styles.note} />
  ) : null;
}

const unitLabel = (chart: { unit: string }) =>
  chart.unit === "households" ? "Households" : "People";

function valueText(chart: { kind: string }, unit: string | undefined, value: number) {
  return chart.kind === "money" ? formatMoney(value) : formatConceptNumber(value, unit, 1);
}

// The two sides of a compared chart, A first: the cohort in scope (or the
// entire dataset) and the `vs=` cohort.
const sideNames = (compare: { a: CohortRef | null; b: CohortRef }) => [
  compare.a?.name ?? "Entire dataset",
  compare.b.name,
];

// One side's numbers on a distribution's bars, in bar order.
// Weighted, `n` is the unweighted units with a value, `ns` those behind each
// bar and `missingN` those missing a value by reason.
type Side = {
  total: number;
  missing: Distribution["missing"];
  counts: number[];
  percents: (number | null)[];
  median: number | null;
  n?: number;
  ns?: (number | undefined)[];
  missingN?: Distribution["missing"];
};

function sides(chart: Distribution): { name: string | null; side: Side }[] {
  const valued = chart.kind === "category" ? chart.bars : chart.buckets,
    a: Side = {
      total: chart.total,
      missing: chart.missing,
      counts: valued.map((row) => row.count),
      percents: valued.map((row) => row.percent),
      median: chart.kind === "category" ? null : chart.median,
      n: chart.n,
      ns: valued.map((row) => row.n),
      missingN: chart.missing_n,
    };
  if (!chart.compare) return [{ name: null, side: a }];
  const [nameA, nameB] = sideNames(chart.compare),
    b = chart.compare.b_side;
  return [
    { name: nameA, side: a },
    {
      name: nameB,
      side: { ...b, median: "median" in b ? b.median : null, ns: b.counts_n, missingN: b.missing_n },
    },
  ];
}

// A distribution's bars; compared, one bar list per side on the shared bars.
// A bar's drill-down narrows both sides, since the link keeps `vs=`.
function Bars({
  chart,
  name,
  unit,
}: {
  chart: Distribution;
  name: string;
  unit: string | undefined;
}) {
  const search = useSearchParams(),
    valued =
      chart.kind === "category"
        ? chart.bars
        : chart.buckets.map((bucket) => ({
            ...bucket,
            key: bucket.label,
            label: formatBucketLabel(bucket.label, unit),
          })),
    rows = (side: Side): BarRow[] => {
      const missingTotal = Object.values(side.missing).reduce(
        (sum, count) => sum + (count ?? 0),
        0,
      );
      return [
        ...valued.map((row, index) => ({
          key: row.key,
          label: row.label,
          count: side.counts[index] ?? 0,
          n: side.ns?.[index],
          share: (side.percents[index] ?? 0) / 100,
          href: href("/", withFilters(search, row.filters)),
        })),
        // Missing values by reason, below the rule, as shares of everyone.
        ...missingReasonSchema.options.flatMap((reason) => {
          const count = side.missing[reason];
          if (!count) return [];
          const label = MISSING_REASON_LABELS[reason];
          return [
            {
              key: `missing-${reason}`,
              label: label.charAt(0).toUpperCase() + label.slice(1),
              count,
              n: side.missingN?.[reason],
              share: count / (side.total + missingTotal),
              missing: reason === "no_record" ? ("no_record" as const) : ("code" as const),
            },
          ];
        }),
      ];
    },
    shown = sides(chart);
  return (
    <div className={chart.compare ? styles.sides : undefined}>
      {shown.map(({ name: sideName, side }, index) => (
        <section key={index} aria-label={sideName ?? undefined}>
          {sideName && <h4 className={styles.sideName}>{sideName}</h4>}
          <p className={styles.note}>
            {unitLabel(chart)}
            {side.median !== null && <> · median {valueText(chart, unit, side.median)}</>}
          </p>
          <BarList
            rows={rows(side)}
            total={side.total}
            totalN={side.n}
            unit={chart.weighting ? chart.unit : undefined}
            caption={sideName ? `${name}: ${sideName}` : name}
            colour={index ? 2 : "accent"}
          />
        </section>
      ))}
    </div>
  );
}

// The concept in each wave: 100 % stacked bars of its states, or the median
// and interquartile range of a number on a shared axis. Compared, each wave
// has a row per side, A then B.
// `order` is the concept's state keys in catalogue order, when it is curated.
function AcrossWaves({
  charts,
  unit,
  order,
}: {
  charts: Distribution[];
  unit: string | undefined;
  order: readonly string[];
}) {
  const first = charts[0];
  if (!first) return null;
  const names = first.compare ? sideNames(first.compare) : null,
    sideLegend = names && (
      <p className={styles.note}>
        A: {names[0]} · B: {names[1]}
      </p>
    );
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
      legendStates = [
        ...shown.map((state, index) => ({ ...state, slot: (index + 1) as StackedState["slot"] })),
        ...(folded ? [{ key: "other", label: "Other", slot: 8 as const }] : []),
      ],
      keyOf = (key: string) => (shown.some((state) => state.key === key) ? key : "other"),
      // One side's segments: `counts` per bar, in bar order.
      segmentsOf = (bars: { key: string; label: string }[], counts: number[]) => {
        const segments = new Map<string, { key: string; label: string; count: number }>();
        bars.forEach((bar, index) => {
          const key = keyOf(bar.key),
            known = segments.get(key);
          segments.set(key, {
            key,
            label: key === "other" ? "Other" : bar.label,
            count: (known?.count ?? 0) + (counts[index] ?? 0),
          });
        });
        return [...segments.values()];
      };
    return (
      <>
        <p className={styles.note}>
          Share of {unitLabel(first).toLowerCase()} with a value in each wave
        </p>
        {sideLegend}
        <StackedBars
          states={legendStates}
          rows={charts.flatMap((chart, index) => {
            if (chart.kind !== "category") return [];
            const wave = `W${index + 1}`,
              a = {
                label: chart.compare ? `${wave} A` : wave,
                segments: segmentsOf(chart.bars, chart.bars.map((bar) => bar.count)),
              };
            return chart.compare
              ? [a, { label: `${wave} B`, segments: segmentsOf(chart.bars, chart.compare.b_side.counts) }]
              : [a];
          })}
        />
      </>
    );
  }
  return (
    <>
      {sideLegend}
      <MedianRanges
        first={first}
        unit={unit}
        rows={charts.flatMap((chart, index) => {
          if (chart.kind === "category") return [];
          const wave = index + 1,
            a = {
              label: chart.compare ? `W${wave} A` : `W${wave}`,
              wave,
              quartiles: chart.quartiles,
              median: chart.median,
              total: chart.total,
              n: chart.n,
              weighted: Boolean(chart.weighting),
            };
          // Side B has no quartiles: its median alone.
          return chart.compare
            ? [a, { label: `W${wave} B`, wave, quartiles: null, ...chart.compare.b_side, weighted: a.weighted }]
            : [a];
        })}
      />
    </>
  );
}

// Rounds the axis outwards to a step of 1, 2 or 5 times a power of ten.
function niceStep(span: number) {
  const raw = span / 2,
    power = 10 ** Math.floor(Math.log10(raw || 1)),
    unit = raw / power;
  return (unit <= 1 ? 1 : unit <= 2 ? 2 : unit <= 5 ? 5 : 10) * power;
}

// One row of the median ranges: a wave, or one side of it when compared.
type RangeRow = {
  label: string;
  wave: number;
  quartiles: [number, number] | null;
  median: number | null;
  total: number;
  // Weighted: `total` is an estimate and `n` the unweighted units behind it.
  n?: number;
  weighted: boolean;
};

function MedianRanges({
  first,
  unit,
  rows,
}: {
  first: Distribution;
  unit: string | undefined;
  rows: RangeRow[];
}) {
  const numbers = rows.flatMap((row) => [
      ...(row.quartiles ?? []),
      ...(row.median === null ? [] : [row.median]),
    ]),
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
                {valueText(first, unit, tick)}
              </span>
            ))}
          </span>
          <span role="columnheader" className={styles.rangeValue}>
            Median, IQR
          </span>
        </div>
        {rows.map(({ label, wave, quartiles, median, total, n, weighted }) => (
          <div role="row" key={label} className={styles.rangeRow}>
            <span role="rowheader">{label}</span>
            <span role="cell" className={styles.track} aria-hidden="true">
              {quartiles && median !== null && (
                <span
                  className={styles.iqr}
                  style={{
                    left: `${at(quartiles[0])}%`,
                    width: `${Math.max(at(quartiles[1]) - at(quartiles[0]), 0.5)}%`,
                    background: `var(--wave-${wave})`,
                  }}
                />
              )}
              {median !== null && (
                <span className={styles.median} style={{ left: `${at(median)}%` }} />
              )}
            </span>
            <span role="cell" className={styles.rangeValue}>
              {median !== null ? (
                <>
                  {valueText(first, unit, median)}
                  <small>
                    {quartiles && (
                      <>
                        {valueText(first, unit, quartiles[0])}–{valueText(first, unit, quartiles[1])}
                        {" · "}
                      </>
                    )}
                    {weighted ? (
                      <>
                        {formatEstimate(total)} {first.unit}
                        {n !== undefined &&
                          (n < LOW_N ? (
                            <em> · n {formatNumber(n)} (low n)</em>
                          ) : (
                            <> · n {formatNumber(n)}</>
                          ))}
                      </>
                    ) : (
                      <>n {formatNumber(total)}</>
                    )}
                  </small>
                </>
              ) : (
                "No values"
              )}
            </span>
          </div>
        ))}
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
  const search = useSearchParams(),
    names = chart.compare ? sideNames(chart.compare) : [null],
    // Compared, side B's cells on the same rows and columns; a cell's
    // drill-down narrows both sides.
    shown = [chart, ...(chart.compare ? [chart.compare.b_side] : [])];
  return (
    // Heatmaps need the card's width, so compared ones stack.
    <div className={chart.compare ? `${styles.sides} ${styles.stacked}` : undefined}>
      {shown.map((side, index) => (
        <section key={index} aria-label={names[index] ?? undefined}>
          {names[index] && <h4 className={styles.sideName}>{names[index]}</h4>}
          <p className={styles.note}>
            {chart.weighting ? formatEstimate(side.total) : formatNumber(side.total)}{" "}
            {chart.unit} with both values
            {chart.weighting && side.n !== undefined && <> (n = {formatNumber(side.n)})</>} ·{" "}
            {chart.weighting ? formatEstimate(side.missing) : formatNumber(side.missing)} missing
            either
          </p>
          <Heatmap
            rowLabel={rowsTitle}
            colLabel={columnsTitle}
            rows={chart.rows.map((row) => row.label)}
            cols={chart.columns.map((column) => column.label)}
            cells={side.cells.map((row) => row.map((cell) => cell.count))}
            n={side.cells.map((row) => row.map((cell) => cell.n))}
            unit={chart.weighting ? chart.unit : undefined}
            basis={basis}
            basisHref={basisHref}
            cellHref={(r, c) =>
              href("/", withFilters(search, chart.cells[r]?.[c]?.filters ?? []))
            }
          />
        </section>
      ))}
    </div>
  );
}
