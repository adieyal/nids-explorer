import { z } from "zod";
import { issueSchema, waveSchema, type Issue } from "@/lib/api";
import {
  BackendError,
  backendJson,
  cohortRefSchema,
  type CohortRef,
} from "@/lib/backend";

// The cohort endpoints (docs/design/phase4.md §7.1–7.3), read on the server.

const count = z.number().int().nonnegative();
const version = z.number().int().positive();
const texts = z.array(z.string());

export const cohortSummarySchema = z.object({
  id: z.string(),
  name: z.string(),
  kind: z.enum(["dynamic", "snapshot"]),
  version,
  wave: waveSchema,
  updated: z.string(),
  status: z.enum(["ok", "invalid"]),
  // Null for a dynamic cohort in the list, and for an invalid one.
  count: count.nullable(),
});

// A cohort an origin names, as it was when the origin was recorded.
const versionRefSchema = z.object({
  id: z.string(),
  name: z.string(),
  version,
  deleted: z.boolean(),
});

const originSchema = z.discriminatedUnion("kind", [
  z.object({
    kind: z.literal("definition"),
    wave: waveSchema,
    filters: texts.nullable(),
    source: versionRefSchema.nullable(),
  }),
  z.object({
    kind: z.literal("set"),
    operation: z.enum(["union", "intersection", "difference"]),
    operands: z.tuple([versionRefSchema, versionRefSchema]),
  }),
]);

export const cohortDetailSchema = cohortSummarySchema.extend({
  created: z.string(),
  issues: z.array(issueSchema),
  warnings: z.array(issueSchema),
  // A dynamic cohort's canonical f= texts ([] is everyone in the wave); null
  // for a snapshot or a rule that cannot be read.
  filters: texts.nullable(),
  // Snapshots only.
  origin: originSchema.nullable(),
});

const listSchema = z.object({ cohorts: z.array(cohortSummarySchema) });

export const versionsSchema = z.object({
  versions: z.array(
    z.object({
      version,
      wave: waveSchema,
      filters: texts.nullable(),
      change: z.enum(["created", "edited", "restored", "imported"]),
      from_version: version.nullable(),
      created: z.string(),
    }),
  ),
});

export const membersSchema = z.object({
  cohort: cohortRefSchema.nullable(),
  wave: waveSchema,
  total: count,
  // Cohort members with no record in `wave`; 0 without a cohort.
  without_record: count,
  page: z.number().int().positive(),
  pages: count,
  size: count,
  columns: texts,
  rows: z.array(z.array(z.union([z.number(), z.string(), z.null()]))),
});

export type CohortSummary = z.infer<typeof cohortSummarySchema>;
export type CohortDetail = z.infer<typeof cohortDetailSchema>;
export type Origin = z.infer<typeof originSchema>;
export type Version = z.infer<typeof versionsSchema>["versions"][number];
export type Members = z.infer<typeof membersSchema>;

const noStore = { cache: "no-store" } as const;
const cohortPath = (id: string) => `/cohorts/${encodeURIComponent(id)}`;

export async function listCohorts(): Promise<CohortSummary[]> {
  return (await backendJson("/cohorts", listSchema, noStore)).cohorts;
}

// 200 even when the cohort is invalid; a missing cohort throws a 404
// BackendError.
export function getCohort(id: string): Promise<CohortDetail> {
  return backendJson(cohortPath(id), cohortDetailSchema, noStore);
}

export async function cohortVersions(id: string): Promise<Version[]> {
  return (await backendJson(`${cohortPath(id)}/versions`, versionsSchema, noStore))
    .versions;
}

// One page of the people in scope: a cohort's members, or everyone with a
// record in `wave`, narrowed by `filters`. `size` 0 asks for the count alone.
export function fetchMembers(query: {
  cohort?: string;
  wave?: number;
  filters?: readonly string[];
  page?: number;
  size?: number;
}): Promise<Members> {
  const params = new URLSearchParams();
  if (query.cohort) params.set("cohort", query.cohort);
  if (query.wave) params.set("wave", String(query.wave));
  for (const text of query.filters ?? []) params.append("f", text);
  if (query.page && query.page > 1) params.set("page", String(query.page));
  if (query.size !== undefined) params.set("size", String(query.size));
  return backendJson(`/members?${params}`, membersSchema, noStore);
}

// The editor's live count: the people a rule selects in `wave`, or the API's
// objections to its filters (a 400) with no count.
export async function ruleCount(
  wave: number,
  filters: readonly string[],
): Promise<{ count: number | null; issues: Issue[] }> {
  try {
    return { count: (await fetchMembers({ wave, filters, size: 0 })).total, issues: [] };
  } catch (error) {
    if (error instanceof BackendError && error.status === 400)
      return {
        count: null,
        issues: error.issues.length ? error.issues : [{ concept: null, message: error.message }],
      };
    throw error;
  }
}

// The editor's wave from its URL; wave 4 when it names none.
export function editorWave(search: URLSearchParams): 1 | 2 | 3 | 4 {
  const wave = Number(search.get("wave"));
  return ([1, 2, 3, 4] as const).find((w) => w === wave) ?? 4;
}

// Why a cohort-scoped request failed: the cohort does not exist (404), or its
// rule no longer validates (409, with the issues).
export type CohortProblemInfo =
  | { code: "cohort_not_found"; message: string; id: string }
  | {
      code: "cohort_invalid";
      message: string;
      cohort: CohortRef;
      issues: Issue[];
    };

// The cohort problem an API error reports, or null for any other error.
export function cohortProblem(error: unknown): CohortProblemInfo | null {
  if (!(error instanceof BackendError)) return null;
  if (error.code === "cohort_not_found")
    return {
      code: error.code,
      message: error.message,
      id: typeof error.cohort === "string" ? error.cohort : "",
    };
  if (error.code === "cohort_invalid" && error.cohort && typeof error.cohort !== "string")
    return {
      code: error.code,
      message: error.message,
      cohort: error.cohort,
      issues: error.issues,
    };
  return null;
}

// The cohort a page's URL names (`cohort=` or `vs=`), or why the page cannot
// show it: it does not exist, or its rule is invalid. None for no id.
export async function scopeCohort(
  id: string | null,
): Promise<{ cohort: CohortDetail | null; problem: CohortProblemInfo | null }> {
  if (!id) return { cohort: null, problem: null };
  let cohort: CohortDetail;
  try {
    cohort = await getCohort(id);
  } catch (error) {
    const problem = cohortProblem(error);
    if (!problem) throw error;
    return { cohort: null, problem };
  }
  if (cohort.status === "ok") return { cohort, problem: null };
  const { name, kind, version, issues } = cohort;
  return {
    cohort,
    problem: {
      code: "cohort_invalid",
      message: `The cohort “${name}” has an invalid rule.`,
      cohort: { id, name, kind, version },
      issues,
    },
  };
}

// The cohorts a page's URL scope names, read before the page's data so that a
// missing or invalid one is shown as such, whichever request would have hit
// it first. `compare` also reads `vs`, for the pages whose endpoints compare.
export async function loadScope(
  scope: { cohort: string | null; vs: string | null },
  { compare = false }: { compare?: boolean } = {},
): Promise<{
  cohort: CohortDetail | null;
  vs: CohortDetail | null;
  problem: CohortProblemInfo | null;
}> {
  const [a, b] = await Promise.all([
    scopeCohort(scope.cohort),
    scopeCohort(compare ? scope.vs : null),
  ]);
  return { cohort: a.cohort, vs: b.cohort, problem: a.problem ?? b.problem };
}

// What a Server Action reports back to its form.
export type ActionState =
  | { status: "idle" }
  | { status: "done" }
  | {
      status: "failed";
      message: string;
      issues: Issue[];
      // The cohort changed since the form was rendered (409 cohort_stale).
      stale: boolean;
    };
