import { z } from "zod";
import { missingReasonSchema, moduleSchema, waveSchema } from "@/lib/api";
import { backendJson, catalogueReader } from "@/lib/backend";

const codeMap = z.record(z.string(), z.string());

const sourceSchema = z.object({
  module: moduleSchema,
  column: z.string(),
  group: z.string(),
  codes: codeMap,
  missing: z.array(z.number().int()),
  dropped: codeMap,
});

const bindingSchema = z.object({
  waves: z.array(waveSchema),
  minimum: z.number().nullable(),
  maximum: z.number().nullable(),
  sources: z.array(sourceSchema),
});

export const conceptSchema = z.object({
  key: z.string(),
  title: z.string(),
  entity: z.enum(["person", "household"]),
  kind: z.enum(["category", "number", "money"]),
  unit: z.string(),
  note: z.string(),
  states: z.array(z.object({ key: z.string(), label: z.string() })),
  waves: z.array(waveSchema),
  bindings: z.array(bindingSchema),
});
export type Concept = z.infer<typeof conceptSchema>;
export type Binding = z.infer<typeof bindingSchema>;

const readCatalogue = catalogueReader(
  z.object({ concepts: z.array(conceptSchema) }),
);

const waveCoverageSchema = z.object({
  wave: waveSchema,
  observed: z.number().int().nonnegative(),
  states: z.record(z.string(), z.number().int().nonnegative()).nullable(),
  missing: z.partialRecord(missingReasonSchema, z.number().int().positive()),
});
export type WaveCoverage = z.infer<typeof waveCoverageSchema>;

export const coverageSchema = z.object({
  key: z.string(),
  waves: z.array(waveCoverageSchema),
});

export async function listConcepts(): Promise<Concept[]> {
  return (await readCatalogue()).concepts;
}

// The curated concept called `key`, or undefined if there is none.
export async function findConcept(key: string): Promise<Concept | undefined> {
  return (await listConcepts()).find((concept) => concept.key === key);
}

export async function conceptCoverage(key: string): Promise<WaveCoverage[]> {
  const path = `/concepts/${encodeURIComponent(key)}/coverage`;
  return (await backendJson(path, coverageSchema)).waves;
}
