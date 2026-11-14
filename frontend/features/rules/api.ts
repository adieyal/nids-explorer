import { z } from "zod";
import { jsonRequest, waveSchema } from "@/lib/api";

// The rule and definition checks (docs/design/phase5.md §8.1, §8.2), read in
// the browser through the /api rewrite so that a newer keystroke can abort
// the request before it.

// A problem with a rule or definition; `start` and `end` are code point
// offsets into the checked text, null when it has no place in it.
export const diagnosticSchema = z.object({
  message: z.string(),
  concept: z.string().nullable(),
  start: z.number().int().nonnegative().nullable(),
  end: z.number().int().nonnegative().nullable(),
});
export type Diagnostic = z.infer<typeof diagnosticSchema>;

const count = z.number().int().nonnegative();

export const ruleCheckSchema = z.object({
  ok: z.boolean(),
  // The compact `f=` texts, one per top-level conjunct; null with errors.
  filters: z.array(z.string()).nullable(),
  readable: z.string().nullable(),
  errors: z.array(diagnosticSchema),
  warnings: z.array(diagnosticSchema),
  count: count.nullable(),
  population: count.nullable(),
  sql: z.string().nullable(),
  elapsed_ms: count.nullable(),
});
export type RuleCheck = z.infer<typeof ruleCheckSchema>;

export const definitionCheckSchema = z.object({
  ok: z.boolean(),
  errors: z.array(diagnosticSchema),
  warnings: z.array(diagnosticSchema),
  readable: z.string().nullable(),
  kind: z.enum(["category", "number", "money"]).nullable(),
  unit: z.string().nullable(),
  entity: z.enum(["person", "household"]).nullable(),
  waves: z.array(waveSchema).nullable(),
  states: z.array(z.object({ key: z.string(), label: z.string() })).nullable(),
});
export type DefinitionCheck = z.infer<typeof definitionCheckSchema>;

export type RuleCheckRequest = {
  text: string;
  wave: number;
  cohort: string | null;
  count: boolean;
  sql: boolean;
};

const post = (body: unknown, signal?: AbortSignal): RequestInit => ({
  method: "POST",
  headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body),
  signal,
});

export async function checkRule(
  request: RuleCheckRequest,
  signal?: AbortSignal,
): Promise<RuleCheck> {
  return ruleCheckSchema.parse(await jsonRequest("/api/rules/check", post(request, signal)));
}

export async function checkDefinition(
  definition: string,
  key: string | null,
  signal?: AbortSignal,
): Promise<DefinitionCheck> {
  return definitionCheckSchema.parse(
    await jsonRequest("/api/concepts/check", post({ definition, key }, signal)),
  );
}

// A saved user concept (`POST /concepts`, 201): the fields the editor reads
// of the concept detail.
export const savedConceptSchema = z.object({
  key: z.string(),
  title: z.string(),
  provenance: z.literal("user"),
  definition: z.string().nullable(),
  status: z.enum(["ok", "invalid"]),
  issues: z.array(diagnosticSchema),
});
