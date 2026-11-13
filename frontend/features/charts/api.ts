import { z } from "zod";
import { missingReasonSchema } from "@/lib/api";
import { findConcept } from "@/features/concepts";
import { BackendError, backendJson } from "@/lib/backend";
import { chartTexts, dataText, parseChart, type ChartSpec } from "./params";

// `/distribution`: one concept's bars or buckets over the selection, or a
// crosstab against a second concept. Charts are fetched on the server with the
// browser's cookie, so the saved cohort applies. Every `filters` list is the
// complete `f=` list of its drill-down.

const count = z.number().int().nonnegative();
const percent = z.number().nullable();
const filters = z.array(z.string());
const unit = z.enum(["people", "households"]);
// Missing values by reason; reasons that do not occur are left out.
const missing = z.partialRecord(missingReasonSchema, count);

const categorySchema = z.object({
  concept: z.string(),
  kind: z.literal("category"),
  unit,
  total: count,
  bars: z.array(
    z.object({ key: z.string(), label: z.string(), count, percent, filters }),
  ),
  missing,
});

const numberSchema = z.object({
  concept: z.string(),
  kind: z.enum(["number", "money"]),
  unit,
  total: count,
  buckets: z.array(
    z.object({
      label: z.string(),
      minimum: z.number().nullable(),
      maximum: z.number().nullable(),
      upper_inclusive: z.boolean(),
      count,
      percent,
      filters,
    }),
  ),
  missing,
  median: z.number().nullable(),
  // The lower and upper quartile; null without observed values.
  quartiles: z.tuple([z.number(), z.number()]).nullable(),
});

const distributionSchema = z.discriminatedUnion("kind", [
  categorySchema,
  numberSchema,
]);

const heading = z.object({ key: z.string(), label: z.string() });

// `missing` counts the units missing either concept's value.
const crosstabSchema = z.object({
  concept: z.string(),
  by: z.string(),
  unit,
  rows: z.array(heading),
  columns: z.array(heading),
  cells: z.array(z.array(z.object({ count, row_percent: percent, filters }))),
  row_totals: z.array(count),
  column_totals: z.array(count),
  total: count,
  missing: count,
});

export type Distribution = z.infer<typeof distributionSchema>;
export type Crosstab = z.infer<typeof crosstabSchema>;
export type ChartData =
  | { kind: "distribution"; data: Distribution }
  | { kind: "crosstab"; data: Crosstab }
  // One distribution per wave, W1 to W4.
  | { kind: "waves"; data: Distribution[] };
// A chart with the titles of its concepts by key, or why it could not be
// loaded.
export type ChartResult =
  | { chart: ChartData; titles: Record<string, string> }
  | { error: string };

const WAVES = [1, 2, 3, 4] as const;
const titleSchema = z.object({ title: z.string() });

// A concept's title: the curated catalogue's, else the backend's definition
// of an automatic concept (a raw column), else its key.
async function conceptTitle(key: string): Promise<string> {
  const curated = await findConcept(key);
  if (curated) return curated.title;
  try {
    const path = `/concepts/${encodeURIComponent(key)}`;
    return (await backendJson(path, titleSchema)).title;
  } catch (error) {
    if (error instanceof BackendError) return key;
    throw error;
  }
}

// The chart over `selection` (its `wave` and filter parameters). An
// across-wave chart is four distributions, one per wave, over the same
// filters: each wave's own selection.
async function fetchChart(
  selection: URLSearchParams,
  chart: ChartSpec,
  cookie: string,
): Promise<ChartData> {
  const init = { cache: "no-store" } as const;
  const path = (wave?: number) => {
    const query = new URLSearchParams(selection);
    query.set("concept", chart.concept);
    if (chart.by) query.set("by", chart.by);
    if (wave) query.set("wave", String(wave));
    return `/distribution?${query.toString()}`;
  };
  if (chart.waves)
    return {
      kind: "waves",
      data: await Promise.all(
        WAVES.map((wave) =>
          backendJson(path(wave), distributionSchema, init, cookie),
        ),
      ),
    };
  return chart.by
    ? { kind: "crosstab", data: await backendJson(path(), crosstabSchema, init, cookie) }
    : {
        kind: "distribution",
        data: await backendJson(path(), distributionSchema, init, cookie),
      };
}

// The chart `text` (a `c=` parameter) over `selection`; an API error is the
// result rather than thrown, so one failed chart leaves the others.
export async function loadChart(
  selection: URLSearchParams,
  text: string,
  cookie: string,
): Promise<ChartResult> {
  const chart = parseChart(text);
  if (!chart) return { error: `“${text}” is not a chart.` };
  const keys = [chart.concept, ...(chart.by ? [chart.by] : [])];
  try {
    const [data, ...titles] = await Promise.all([
      fetchChart(selection, chart, cookie),
      ...keys.map(conceptTitle),
    ]);
    return {
      chart: data,
      titles: Object.fromEntries(keys.map((key, index) => [key, titles[index]])),
    };
  } catch (error) {
    if (error instanceof BackendError) return { error: error.message };
    throw error;
  }
}

// Every chart the overview URL `search` lists, fetched in parallel over the
// URL's selection (its wave and filters), keyed by the chart's data text
// (dataText: charts that differ only in their percentage basis share data).
export async function loadCharts(
  search: URLSearchParams,
  cookie: string,
): Promise<Record<string, ChartResult>> {
  const selection = new URLSearchParams(search);
  for (const name of ["c", "add", "page", "sort", "concept", "by"])
    selection.delete(name);
  const texts = [
    ...new Set(
      chartTexts(search).flatMap((text) => {
        const chart = parseChart(text);
        return chart ? [dataText(chart)] : [];
      }),
    ),
  ];
  const results = await Promise.all(
    texts.map((text) => loadChart(selection, text, cookie)),
  );
  return Object.fromEntries(texts.map((text, index) => [text, results[index]]));
}
