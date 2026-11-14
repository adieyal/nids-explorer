// Server-side page loading: Server Component routes fetch their view from
// Python, hydrate it with the catalogue, and pass it to their components as
// props. Validation happens here, on the server, only.
import { notFound } from "next/navigation";
import type { Page, View } from "./api";
import { BackendError, backendJson } from "./backend";
import { hydrate, readCatalogue, wirePageSchema } from "./protocol";

// The `page` view at backend `path` (its route path) for the URL's `search`,
// hydrated with variable definitions. `search` carries the cohort scope
// (`cohort=`, `vs=`) like any other parameter. The page JSON and the catalogue
// are fetched in parallel. An unknown record (404) renders the not-found page,
// unless the 404 is a missing cohort, which the page shows as such; other API
// errors throw a BackendError.
export async function loadPage<K extends Page["page"]>(
  page: K,
  path: string,
  search: URLSearchParams,
): Promise<View<K>> {
  const query = search.size ? `?${search}` : "";
  const [wire, catalog] = await Promise.all([
    backendJson(path + query, wirePageSchema, { cache: "no-store" }),
    readCatalogue(),
  ]).catch((error: unknown) => {
    if (
      error instanceof BackendError &&
      error.status === 404 &&
      error.code !== "cohort_not_found"
    )
      notFound();
    throw error;
  });
  if (wire.page !== page)
    throw new Error(`Expected a ${page} view but received ${wire.page}.`);
  if (wire.metadata_version !== catalog.version)
    throw new Error(
      "Survey metadata changed while loading. Reload this page.",
    );
  return hydrate(wire, catalog) as View<K>;
}

// A route's `searchParams` as the URLSearchParams loadPage takes.
export function searchOf(
  params: Record<string, string | string[] | undefined>,
): URLSearchParams {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params))
    for (const item of [value ?? []].flat()) search.append(key, item);
  return search;
}

// What a page shows when its view could not be loaded: the API's message and
// its objections to the URL's filters. Anything other than an API error (and
// Next's own notFound) is rethrown to the error boundary.
export function viewError(error: unknown): {
  message: string;
  issues: string[];
  // The API's machine-readable code, such as "weights_unavailable".
  code: string | null;
} {
  if (!(error instanceof BackendError)) throw error;
  return {
    message: error.message,
    issues: error.issues.map((issue) =>
      issue.concept ? `${issue.concept}: ${issue.message}` : issue.message,
    ),
    code: error.code,
  };
}
