import { z } from "zod";
import { compareSchema, missingReasonSchema, weightingSchema } from "@/lib/api";
import { findConcept } from "@/features/concepts";
import { BackendError, backendJson } from "@/lib/backend";
import { chartTexts, dataText, parseChart, type ChartSpec } from "./params";

// `/distribution`: one concept's bars or buckets over the selection, or a
// crosstab against a second concept, fetched on the server over the selection,
// whose query carries the cohort scope. Every `filters` list is the complete
// `f=` list of its drill-down.

const count = z.number().int().nonnegative();
const percent = z.number().nullable();
const filters = z.array(z.string());
const unit = z.enum(["people", "households"]);
// Missing values by reason; reasons that do not occur are left out.
const missing = z.partialRecord(missingReasonSchema, count);

// Weighted responses (docs/design/phase7.md §2.5) carry the unweighted number
// of units beside every estimate, and say how it was weighted. Both are absent
// from an unweighted response.
const weighting = weightingSchema.nullish();
const sample = count.optional();
// Unweighted units missing a value, by reason.
const missingN = z.partialRecord(missingReasonSchema, count).optional();

// With `vs=`, side B on side A's bars or buckets (docs/design/phase4.md §5.3):
// one count and percentage per bar, in the same order. Weighted, `n` is the
// units with a value and `ns` the unweighted units per bar (the design says
// side B gains "the same n fields" without naming them).
const barsSide = {
  total: count,
  counts: z.array(count),
  percents: z.array(percent),
  missing,
  n: sample,
  ns: z.array(count).optional(),
  missing_n: missingN,
  weighting,
};

const categorySchema = z.object({
  concept: z.string(),
  kind: z.literal("category"),
  unit,
  total: count,
  n: sample,
  weighting,
  bars: z.array(
    z.object({ key: z.string(), label: z.string(), count, n: sample, percent, filters }),
  ),
  missing,
  missing_n: missingN,
  compare: compareSchema(z.object(barsSide)).optional(),
});

const numberSchema = z.object({
  concept: z.string(),
  kind: z.enum(["number", "money"]),
  unit,
  total: count,
  n: sample,
  weighting,
  buckets: z.array(
    z.object({
      label: z.string(),
      minimum: z.number().nullable(),
      maximum: z.number().nullable(),
      upper_inclusive: z.boolean(),
      count,
      n: sample,
      percent,
      filters,
    }),
  ),
  missing,
  missing_n: missingN,
  median: z.number().nullable(),
  // The lower and upper quartile; null without observed values.
  quartiles: z.tuple([z.number(), z.number()]).nullable(),
  // Side B has a median but no quartiles.
  compare: compareSchema(
    z.object({ ...barsSide, median: z.number().nullable() }),
  ).optional(),
});

export const distributionSchema = z.discriminatedUnion("kind", [
  categorySchema,
  numberSchema,
]);

const heading = z.object({ key: z.string(), label: z.string() });

const cell = { count, n: sample, row_percent: percent };

// `missing` counts the units missing either concept's value.
export const crosstabSchema = z.object({
  concept: z.string(),
  by: z.string(),
  unit,
  rows: z.array(heading),
  columns: z.array(heading),
  cells: z.array(z.array(z.object({ ...cell, filters }))),
  row_totals: z.array(count),
  row_n: z.array(count).optional(),
  column_totals: z.array(count),
  column_n: z.array(count).optional(),
  total: count,
  n: sample,
  missing: count,
  weighting,
  // Side B's cells on the shared rows and columns.
  compare: compareSchema(
    z.object({
      total: count,
      n: sample,
      cells: z.array(z.array(z.object(cell))),
      row_totals: z.array(count),
      row_n: z.array(count).optional(),
      column_totals: z.array(count),
      column_n: z.array(count).optional(),
      missing: count,
      weighting,
    }),
  ).optional(),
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
          backendJson(path(wave), distributionSchema, init),
        ),
      ),
    };
  return chart.by
    ? { kind: "crosstab", data: await backendJson(path(), crosstabSchema, init) }
    : {
        kind: "distribution",
        data: await backendJson(path(), distributionSchema, init),
      };
}

// The chart `text` (a `c=` parameter) over `selection`; an API error is the
// result rather than thrown, so one failed chart leaves the others.
export async function loadChart(
  selection: URLSearchParams,
  text: string,
): Promise<ChartResult> {
  const chart = parseChart(text);
  if (!chart) return { error: `“${text}” is not a chart.` };
  const keys = [chart.concept, ...(chart.by ? [chart.by] : [])];
  try {
    const [data, ...titles] = await Promise.all([
      fetchChart(selection, chart),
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
    texts.map((text) => loadChart(selection, text)),
  );
  return Object.fromEntries(texts.map((text, index) => [text, results[index]]));
}
