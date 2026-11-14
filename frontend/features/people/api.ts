import { z } from "zod";
import type { ConceptCardData } from "@/features/domains";
import { personFlagSchema, raiseFlags, type RaisedFlag } from "@/features/quality";
import { indicatorSchema, timelineCellSchema, waveSchema, weightingSchema } from "@/lib/api";
import { BackendError, backendJson } from "@/lib/backend";
import { readCatalogue, variableFor } from "@/lib/protocol";
import { notFound } from "next/navigation";

// `GET /people/<pid>/timeline` (docs/design/phase3.md §4.5): one person across
// the waves for the header concepts and a domain's concepts, with the
// percentile card of the selected row (`cell`) at the selected wave.

const statusSchema = z.enum(["observed", "deceased", "no_evidence"]);

export const timelineSchema = z.object({
  pid: z.number(),
  domain: z.string(),
  waves: z
    .array(
      z.object({
        wave: waveSchema,
        status: statusSchema,
        // The person_wave household; set in deceased waves too.
        hhid: z.number().nullable(),
      }),
    )
    .length(4),
  rows: z.array(
    z.union([
      z.object({ concept: z.string(), cells: z.array(timelineCellSchema).length(4) }),
      z.object({ concept: z.string(), removed: z.literal(true) }),
    ]),
  ),
  // Only the automatic concepts among the rows; curated ones are in the
  // catalogue.
  concepts: z.record(
    z.string(),
    z.object({
      title: z.string(),
      kind: z.enum(["category", "number", "money"]),
      unit: z.string(),
      states: z.array(z.object({ key: z.string(), label: z.string() })),
    }),
  ),
  // The person's raised data-quality flags; empty when none.
  flags: z.array(personFlagSchema),
  detail: z
    .object({
      card: indicatorSchema
        .omit({ indicator: true, variable: true })
        .extend({
          indicator_id: z.string(),
          variable_id: z.string().nullable(),
          // How the card's percentile and shares were weighted, with `weights=`.
          weighting: weightingSchema.nullish(),
        }),
      indicator: indicatorSchema.shape.indicator,
    })
    .nullable(),
});

type Wire = z.infer<typeof timelineSchema>;
export type TimelineStatus = z.infer<typeof statusSchema>;
export type TimelineCell = z.infer<typeof timelineCellSchema>;
export type Timeline = Omit<Wire, "detail" | "flags"> & {
  detail: ConceptCardData | null;
  flags: RaisedFlag[];
};

// The query parameters the timeline reads; `cohort` is the population the
// opened cell's card compares with.
const TIMELINE_PARAMS = ["wave", "domain", "cell", "cohort", "weights"];

// The timeline for the person page's URL `search`. An unknown person renders
// the not-found page; other API errors throw a BackendError.
export async function loadTimeline(
  pid: string,
  search: URLSearchParams,
): Promise<Timeline> {
  const query = new URLSearchParams();
  for (const key of TIMELINE_PARAMS) {
    const value = search.get(key);
    if (value !== null) query.set(key, value);
  }
  const path = `/people/${encodeURIComponent(pid)}/timeline${query.size ? `?${query}` : ""}`;
  const [wire, catalog] = await Promise.all([
    backendJson(path, timelineSchema, { cache: "no-store" }),
    readCatalogue(),
  ]).catch((error: unknown) => {
    if (error instanceof BackendError && error.status === 404) notFound();
    throw error;
  });
  const { detail } = wire;
  return {
    ...wire,
    flags: raiseFlags(catalog.quality_flags, wire.flags),
    detail: detail && {
      ...detail.card,
      indicator: detail.indicator,
      variable:
        detail.card.variable_id === null
          ? null
          : variableFor(catalog, detail.card.variable_id),
    },
  };
}
