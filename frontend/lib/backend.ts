import { z } from "zod";

// Server-side access to the Python API. Server Components call Python
// directly, not through the /api rewrite the browser uses.
const BACKEND_URL = process.env.NIDS_BACKEND_URL ?? "http://127.0.0.1:8767";

const errorSchema = z.object({
  error: z.object({ status: z.number(), message: z.string() }),
});

export class BackendError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "BackendError";
  }
}

// Fetches a JSON endpoint and parses it with `schema`. A non-2xx response
// throws a BackendError carrying the API's own error message.
export async function backendJson<T extends z.ZodType>(
  path: string,
  schema: T,
  init: RequestInit = { cache: "no-store" },
): Promise<z.output<T>> {
  const response = await fetch(new URL(path, BACKEND_URL), {
    ...init,
    headers: { Accept: "application/json" },
  });
  const body: unknown = await response.json();
  if (!response.ok) {
    const parsed = errorSchema.safeParse(body);
    throw new BackendError(
      response.status,
      parsed.success
        ? parsed.data.error.message
        : `The explorer API answered ${response.status}.`,
    );
  }
  return schema.parse(body);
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
