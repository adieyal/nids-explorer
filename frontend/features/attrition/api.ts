import { z } from "zod";
import { waveSchema } from "@/lib/api";
import { backendJson } from "@/lib/backend";
import { backendQuery, type AttritionParams } from "./params";

// `GET /attrition` (docs/design/phase7.md §3.3). The fixtures,
// tests/fixtures/phase7/attrition.json and attrition_weighted.json, parse with
// this schema.

// The classes of a followed person in a later wave, in the order the API sends
// them (ADR 0021).
export const CLASSES = [
  "retained",
  "attrited",
  "not_followed",
  "deceased",
  "no_evidence",
  "unrecorded",
] as const;
export type AttritionClass = (typeof CLASSES)[number];

const count = z.number().int().nonnegative();
const classSchema = z.enum(CLASSES);

// How an estimate was weighted (docs/design/phase7.md §2.5): the people in the
// cohort who carry the weight, those left out, and the population estimated.
const unitSchema = z.enum(["people", "households"]);
export const weightingSchema = z.object({
  kind: z.enum(["cs", "panel"]),
  concept: z.string(),
  wave: waveSchema,
  unit: unitSchema,
  covered: count,
  uncovered: count,
  population: count,
});

const rowSchema = z.object({
  key: z.string(),
  label: z.string(),
  retained: count,
  attrited: count,
  // Weighted only: the units behind retained and attrited.
  n: z.tuple([count, count]).optional(),
  // Percent, 0–100; null when nobody in the row is retained or attrited.
  rate: z.number().nullable(),
});

const comparisonSchema = z.object({
  concept: z.string(),
  unit: unitSchema,
  rows: z.array(rowSchema),
  // Units missing the concept at baseline: [retained, attrited].
  missing: z.tuple([count, count]),
  // Weighted only: the units behind `missing`.
  missing_n: z.tuple([count, count]).optional(),
  // Medians at baseline, [retained, attrited]; null for a category.
  medians: z.tuple([z.number().nullable(), z.number().nullable()]).nullable(),
});

export const attritionSchema = z.object({
  baseline_wave: waveSchema,
  at: waveSchema,
  // Weighted, the population estimated, and `size_n` the people behind it.
  size: count,
  size_n: count.optional(),
  filters: z.array(z.string()),
  // Null when unweighted.
  weighting: weightingSchema.nullable(),
  classes: z.array(classSchema),
  // The `f=` text that selects each class at `at`; null where no predicate
  // expresses the class.
  class_filters: z.object({
    retained: z.string().nullable(),
    attrited: z.string().nullable(),
    not_followed: z.string().nullable(),
    deceased: z.string().nullable(),
    no_evidence: z.string().nullable(),
    unrecorded: z.string().nullable(),
  }),
  // Every wave after the baseline; `counts` follows `classes`.
  waves: z.array(
    z.object({
      wave: waveSchema,
      counts: z.array(count),
      // Weighted only: the people behind each count.
      n: z.array(count).optional(),
    }),
  ),
  // Overall percent attrited at `at`; null when nobody is retained or attrited.
  rate: z.number().nullable(),
  comparisons: z.array(comparisonSchema),
});

export type Attrition = z.infer<typeof attritionSchema>;
export type Weighting = z.infer<typeof weightingSchema>;
export type BaselineComparison = Attrition["comparisons"][number];

// The attrition of the cohort the page URL `search` names, for `params`.
export async function loadAttrition(
  search: URLSearchParams,
  params: AttritionParams,
): Promise<Attrition> {
  return backendJson(`/attrition?${backendQuery(search, params)}`, attritionSchema, {
    cache: "no-store",
  });
}
