import { z } from "zod";
import { issueSchema, type Issue } from "./api";

// Server-side access to the Python API. Server Components call Python
// directly, not through the /api rewrite the browser uses.
const BACKEND_URL = process.env.NIDS_BACKEND_URL ?? "http://127.0.0.1:8767";

// A cohort as an error names it: its id alone when it does not exist (404),
// else its reference (docs/design/phase4.md §7.1).
export const cohortRefSchema = z.object({
  id: z.string(),
  name: z.string(),
  kind: z.enum(["dynamic", "snapshot"]),
  version: z.number().int().positive(),
});
export type CohortRef = z.infer<typeof cohortRefSchema>;

// The error envelope (§7). `code`, `issues` and `cohort` are optional; older
// routes answer invalid filters with the issues beside `error` instead.
const errorSchema = z.object({
  error: z.object({
    status: z.number(),
    message: z.string(),
    code: z.string().optional(),
    issues: z.array(issueSchema).optional(),
    cohort: z.union([z.string(), cohortRefSchema]).optional(),
  }),
  issues: z.array(issueSchema).optional(),
});

export class BackendError extends Error {
  constructor(
    readonly status: number,
    message: string,
    readonly issues: Issue[] = [],
    // The envelope's machine-readable code, such as "cohort_invalid".
    readonly code: string | null = null,
    readonly cohort: CohortRef | string | null = null,
  ) {
    super(message);
    this.name = "BackendError";
  }
}

// Fetches `path` from the API. A 204 answers undefined; a non-2xx response
// throws a BackendError carrying the API's own error message.
async function backendRequest(path: string, init: RequestInit): Promise<unknown> {
  const response = await fetch(new URL(path, BACKEND_URL), init);
  if (response.status === 204) return undefined;
  const body: unknown = await response.json();
  if (!response.ok) {
    const parsed = errorSchema.safeParse(body);
    if (!parsed.success)
      throw new BackendError(
        response.status,
        `The explorer API answered ${response.status}.`,
      );
    const { error, issues } = parsed.data;
    throw new BackendError(
      response.status,
      error.message,
      error.issues ?? issues ?? [],
      error.code ?? null,
      error.cohort ?? null,
    );
  }
  return body;
}

// Fetches a JSON endpoint and parses it with `schema`. `cookie` forwards the
// browser's cookies, so the saved cohort applies.
export async function backendJson<T extends z.ZodType>(
  path: string,
  schema: T,
  init: RequestInit = { cache: "no-store" },
  cookie = "",
): Promise<z.output<T>> {
  return schema.parse(
    await backendRequest(path, {
      ...init,
      headers: cookie
        ? { Accept: "application/json", Cookie: cookie }
        : { Accept: "application/json" },
    }),
  );
}

// Sends `body` as JSON with `method` (for Server Actions) and parses the
// answer with `schema`; a 204 answer parses as undefined.
export async function backendSend<T extends z.ZodType>(
  path: string,
  method: "POST" | "PUT" | "PATCH" | "DELETE",
  body: unknown,
  schema: T,
): Promise<z.output<T>> {
  return schema.parse(
    await backendRequest(path, {
      method,
      cache: "no-store",
      headers: {
        Accept: "application/json",
        "Content-Type": "application/json",
      },
      body: body === undefined ? undefined : JSON.stringify(body),
    }),
  );
}

const manifestSchema = z.object({ version: z.string(), url: z.string() });

// A reader of the versioned metadata catalogue, parsed with `schema`. The
// catalogue is larger than Next's 2 MB data-cache limit, so each reader keeps
// its parsed result in memory until the catalogue version changes.
export function catalogueReader<T extends z.ZodType>(
  schema: T,
): () => Promise<z.output<T>> {
  let cached: { version: string; value: Promise<z.output<T>> } | undefined;
  return async () => {
    const manifest = await backendJson("/metadata", manifestSchema);
    if (cached?.version !== manifest.version) {
      const value = backendJson(manifest.url, schema);
      cached = { version: manifest.version, value };
      // A failed load is forgotten so the next request retries it.
      value.catch(() => {
        if (cached?.value === value) cached = undefined;
      });
    }
    return cached.value;
  };
}
