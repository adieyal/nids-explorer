import { z } from "zod";
import { issueSchema, missingReasonSchema, moduleSchema, waveSchema } from "@/lib/api";
import { BackendError, backendJson, catalogueReader } from "@/lib/backend";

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

// User concepts (docs/design/phase5.md §8.2). Their keys are `my.<name>`;
// curated and automatic keys never start with `my.`.
export const USER_KEY_PREFIX = "my.";

export function isUserKey(key: string): boolean {
  return key.startsWith(USER_KEY_PREFIX);
}

const statusSchema = z.enum(["ok", "invalid"]);

// One row of `GET /concepts?provenance=user`. An invalid concept has no kind
// or entity and no waves; `issues` say why. Issue offsets are not read here.
export const userConceptSummarySchema = z.object({
  key: z.string(),
  title: z.string(),
  kind: conceptSchema.shape.kind.nullable(),
  unit: z.string().nullable(),
  entity: conceptSchema.shape.entity.nullable(),
  waves: z.array(waveSchema),
  status: statusSchema,
  issues: z.array(issueSchema),
  updated: z.string(),
});
export type UserConceptSummary = z.infer<typeof userConceptSummarySchema>;

const userConceptBase = z.object({
  key: z.string(),
  title: z.string(),
  unit: z.string().nullable(),
  note: z.string(),
  states: conceptSchema.shape.states,
  waves: z.array(waveSchema),
  provenance: z.literal("user"),
  // The readable canonical text; null when the stored document cannot be read.
  definition: z.string().nullable(),
  issues: z.array(issueSchema),
});

// `GET /concepts/<key>` for a user concept: whole when `ok`, without kind and
// entity when `invalid`.
export const userConceptSchema = z.discriminatedUnion("status", [
  userConceptBase.extend({
    status: z.literal("ok"),
    kind: conceptSchema.shape.kind,
    entity: conceptSchema.shape.entity,
  }),
  userConceptBase.extend({
    status: z.literal("invalid"),
    kind: z.null(),
    entity: z.null(),
  }),
]);
export type UserConcept = z.infer<typeof userConceptSchema>;

export async function listUserConcepts(): Promise<UserConceptSummary[]> {
  const path = "/concepts?provenance=user";
  return (await backendJson(path, z.object({ concepts: z.array(userConceptSummarySchema) })))
    .concepts;
}

// The user concept called `key`, or undefined if there is none.
export async function getUserConcept(key: string): Promise<UserConcept | undefined> {
  if (!isUserKey(key)) return undefined;
  try {
    return await backendJson(`/concepts/${encodeURIComponent(key)}`, userConceptSchema);
  } catch (error) {
    if (error instanceof BackendError && error.status === 404) return undefined;
    throw error;
  }
}

// What copying a curated derived concept needs (docs/design/phase6.md §5.1):
// `GET /concepts/<key>`'s title and readable definition.
const copySourceSchema = z.object({
  key: z.string(),
  title: z.string(),
  provenance: z.enum(["curated", "automatic", "user"]),
  // Null for a concept read from source fields rather than defined.
  definition: z.string().nullable(),
});
export type CopySource = z.infer<typeof copySourceSchema>;

// The curated concept called `key` as a source to copy: the 404 and the
// concept's other provenances are the API's and the caller's to report.
export async function getCopySource(key: string): Promise<CopySource> {
  return backendJson(`/concepts/${encodeURIComponent(key)}`, copySourceSchema, {
    cache: "no-store",
  });
}
