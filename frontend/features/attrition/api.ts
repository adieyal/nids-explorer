import { z } from "zod";
import { waveSchema } from "@/lib/api";
import { backendJson } from "@/lib/backend";
import { backendQuery, type AttritionParams } from "./params";

// `GET /attrition` (docs/design/phase7.md §3.3). The P7-0 fixture,
// tests/fixtures/phase7/attrition.json, parses with this schema.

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

const rowSchema = z.object({
  key: z.string(),
  label: z.string(),
  retained: count,
  attrited: count,
  // Percent, 0–100; null when nobody in the row is retained or attrited.
  rate: z.number().nullable(),
});

const comparisonSchema = z.object({
  concept: z.string(),
  // The route sends the entity, "person" or "household"; W3 renames both to
  // "people" and "households" (docs/design/phase7.md §2.5).
  unit: z.enum(["person", "household"]),
  rows: z.array(rowSchema),
  // Units missing the concept at baseline: [retained, attrited].
  missing: z.tuple([count, count]),
  // Medians at baseline, [retained, attrited]; null for a category.
  medians: z.tuple([z.number().nullable(), z.number().nullable()]).nullable(),
});

export const attritionSchema = z.object({
  baseline_wave: waveSchema,
  at: waveSchema,
  size: count,
  filters: z.array(z.string()),
  // Always null until W3 adds weights.
  weighting: z.null(),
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
    }),
  ),
  // Overall percent attrited at `at`; null when nobody is retained or attrited.
  rate: z.number().nullable(),
  comparisons: z.array(comparisonSchema),
});

export type Attrition = z.infer<typeof attritionSchema>;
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
