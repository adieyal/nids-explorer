import { z } from "zod";
import { href, jsonRequest, waveSchema } from "@/lib/api";

// `GET /search` (docs/design/phase7.md §1.3), read in the browser through the
// /api rewrite so that a newer keystroke can abort the request before it.

const waves = z.array(waveSchema);

const personItem = z.object({
  pid: z.number().int(),
  gender: z.string().nullable(),
  born: z.number().int().nullable(),
  waves,
});
const householdItem = z.object({
  wave: waveSchema,
  hhid: z.number().int(),
  residents: z.number().int().nullable(),
});
const cohortItem = z.object({
  id: z.string(),
  name: z.string(),
  kind: z.enum(["dynamic", "snapshot"]),
  wave: waveSchema,
});
const viewItem = z.object({
  id: z.string(),
  name: z.string(),
  page: z.enum(["overview", "transitions"]),
  params: z.array(z.tuple([z.string(), z.string()])),
});
const conceptItem = z.object({
  key: z.string(),
  title: z.string(),
  kind: z.enum(["category", "number", "money"]),
  entity: z.enum(["person", "household"]),
  waves,
});
const variableItem = z.object({
  module: z.string(),
  column: z.string(),
  label: z.string(),
  waves,
});

const group = <K extends string, I extends z.ZodType>(kind: K, item: I) =>
  z.object({ kind: z.literal(kind), more: z.boolean(), items: z.array(item) });

export const searchSchema = z.object({
  q: z.string(),
  groups: z.array(
    z.discriminatedUnion("kind", [
      group("person", personItem),
      group("household", householdItem),
      group("cohort", cohortItem),
      group("view", viewItem),
      group("concept", conceptItem),
      group("variable", variableItem),
    ]),
  ),
});

export type SearchResults = z.infer<typeof searchSchema>;
export type SearchGroup = SearchResults["groups"][number];
export type SearchKind = SearchGroup["kind"];
export type SearchItem = SearchGroup["items"][number];

// The per-group item count the palette asks for, and the one "Show more" asks
// for (the endpoint's maximum).
export const GROUP_LIMIT = 5,
  MORE_LIMIT = 50;

// `kinds` null searches every group the query's kind allows.
export async function searchRequest(
  q: string,
  kinds: readonly SearchKind[] | null,
  limit: number,
  signal?: AbortSignal,
): Promise<SearchResults> {
  return searchSchema.parse(
    await jsonRequest(
      href("/api/search", new URLSearchParams(), {
        q,
        kinds: kinds ? kinds.join(",") : null,
        limit,
      }),
      { signal },
    ),
  );
}
