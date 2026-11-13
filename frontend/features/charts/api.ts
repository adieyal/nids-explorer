import { z } from "zod";
import { jsonRequest, missingReasonSchema } from "@/lib/api";
import type { ChartSpec } from "./params";

// `/distribution`: one concept's bars or buckets over the selection, or a
// crosstab against a second concept. Charts are fetched in the browser
// through the /api rewrite, like the rest of the overview, so the saved-cohort
// cookie applies. Every `filters` list is the complete `f=` list of its
// drill-down.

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

// The chart over `selection` (its `wave` and `f=` parameters).
export async function fetchChart(
  selection: URLSearchParams,
  chart: ChartSpec,
  signal: AbortSignal,
): Promise<ChartData> {
  const query = new URLSearchParams(selection);
  query.set("concept", chart.concept);
  if (chart.by) query.set("by", chart.by);
  const body = await jsonRequest(`/api/distribution?${query.toString()}`, {
    signal,
  });
  return chart.by
    ? { kind: "crosstab", data: crosstabSchema.parse(body) }
    : { kind: "distribution", data: distributionSchema.parse(body) };
}
