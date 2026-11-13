import { z } from "zod";
import { missingReasonSchema } from "@/lib/api";
import { BackendError, backendJson } from "@/lib/backend";
import { chartTexts, parseChart, type ChartSpec } from "./params";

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
  | { kind: "crosstab"; data: Crosstab };
// A chart, or why it could not be loaded.
export type ChartResult = { chart: ChartData } | { error: string };

// The chart over `selection` (its `wave` and filter parameters).
async function fetchChart(
  selection: URLSearchParams,
  chart: ChartSpec,
  cookie: string,
): Promise<ChartData> {
  const query = new URLSearchParams(selection);
  query.set("concept", chart.concept);
  if (chart.by) query.set("by", chart.by);
  const path = `/distribution?${query.toString()}`,
    init = { cache: "no-store" } as const;
  return chart.by
    ? { kind: "crosstab", data: await backendJson(path, crosstabSchema, init, cookie) }
    : {
        kind: "distribution",
        data: await backendJson(path, distributionSchema, init, cookie),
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
  try {
    return { chart: await fetchChart(selection, chart, cookie) };
  } catch (error) {
    if (error instanceof BackendError) return { error: error.message };
    throw error;
  }
}

// Every chart the overview URL `search` lists, fetched in parallel over the
// URL's selection (its wave and filters), keyed by `c=` text.
export async function loadCharts(
  search: URLSearchParams,
  cookie: string,
): Promise<Record<string, ChartResult>> {
  const selection = new URLSearchParams(search);
  for (const name of ["c", "add", "page", "sort", "concept", "by"])
    selection.delete(name);
  const texts = [...new Set(chartTexts(search))].filter(parseChart);
  const results = await Promise.all(
    texts.map((text) => loadChart(selection, text, cookie)),
  );
  return Object.fromEntries(texts.map((text, index) => [text, results[index]]));
}
