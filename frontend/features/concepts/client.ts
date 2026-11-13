// Browser-side reads of the concept endpoints, through the /api rewrite, for
// interactive leaves (the concept picker, filter chips, the variable guide).
import { z } from "zod";
import { jsonRequest, waveSchema } from "@/lib/api";
import { conceptSchema, coverageSchema, type WaveCoverage } from "./api";

const provenanceSchema = z.enum(["curated", "automatic"]);

const summarySchema = z.object({
  key: z.string(),
  title: z.string(),
  entity: conceptSchema.shape.entity,
  kind: conceptSchema.shape.kind,
  provenance: provenanceSchema,
  waves: z.array(waveSchema),
});
// A search result: curated concepts come first, automatic ones are not
// harmonised across waves.
export type ConceptSummary = z.infer<typeof summarySchema>;

const entrySchema = conceptSchema.extend({ provenance: provenanceSchema });
// Any concept, curated or automatic, with where its definition comes from.
export type ConceptEntry = z.infer<typeof entrySchema>;

export async function searchConcepts(
  text: string,
  limit: number,
  signal: AbortSignal,
): Promise<ConceptSummary[]> {
  const query = new URLSearchParams({ q: text, limit: String(limit) });
  return z
    .array(summarySchema)
    .parse(await jsonRequest(`/api/concepts/search?${query}`, { signal }));
}

// Definitions only change with a new release, so each key is fetched once per
// page load; a failed fetch is forgotten so the next call retries it.
const entries = new Map<string, Promise<ConceptEntry>>();

export function conceptEntry(key: string): Promise<ConceptEntry> {
  let entry = entries.get(key);
  if (!entry) {
    entry = jsonRequest(`/api/concepts/${encodeURIComponent(key)}`).then(
      (body) => entrySchema.parse(body),
    );
    entries.set(key, entry);
    entry.catch(() => entries.delete(key));
  }
  return entry;
}

export async function conceptCoverageFor(key: string): Promise<WaveCoverage[]> {
  const path = `/api/concepts/${encodeURIComponent(key)}/coverage`;
  return coverageSchema.parse(await jsonRequest(path)).waves;
}

// The automatic concept key for a raw column, or null for the modules that
// have none (docs/adr/0001, amendment). Text columns have none either; the API
// answers 404 for them.
export function automaticKey(module: string, column: string): string | null {
  return module === "admin" || module === "household_membership"
    ? null
    : `${module}.${column}`;
}
