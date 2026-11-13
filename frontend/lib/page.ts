// Server-side page loading: Server Component routes fetch their view from
// Python, hydrate it with the catalogue and the session, and pass it to their
// components as props. Validation happens here, on the server, only.
import { notFound } from "next/navigation";
import { cache } from "react";
import type { Page, View } from "./api";
import { BackendError, backendJson, catalogueReader } from "./backend";
import {
  hydrate,
  metadataSchema,
  sessionSchema,
  wirePageSchema,
  type Session,
} from "./protocol";

const readCatalogue = catalogueReader(metadataSchema);

// The saved cohorts and the active one. Cached per request, so the shell and
// the page share one fetch.
export const loadSession = cache(
  (cookie: string): Promise<Session> =>
    backendJson("/session", sessionSchema, { cache: "no-store" }, cookie),
);

// The `page` view at backend `path` (its route path) for the URL's `search`,
// hydrated with variable definitions and the session. The page JSON, the
// session and the catalogue are fetched in parallel. An unknown record (404)
// renders the not-found page; other API errors throw a BackendError.
export async function loadPage<K extends Page["page"]>(
  page: K,
  path: string,
  search: URLSearchParams,
  cookie: string,
): Promise<View<K>> {
  const query = search.size ? `?${search}` : "";
  const [wire, session, catalog] = await Promise.all([
    backendJson(path + query, wirePageSchema, { cache: "no-store" }, cookie),
    loadSession(cookie),
    readCatalogue(),
  ]).catch((error: unknown) => {
    if (error instanceof BackendError && error.status === 404) notFound();
    throw error;
  });
  if (wire.page !== page)
    throw new Error(`Expected a ${page} view but received ${wire.page}.`);
  if (wire.metadata_version !== catalog.version)
    throw new Error(
      "Survey metadata changed while loading. Reload this page.",
    );
  if (
    (session.active_cohort?.identifier ?? null) !== wire.active_cohort_id ||
    session.revision !== wire.session_revision
  )
    throw new Error(
      "The active cohort changed while loading. Try this selection again.",
    );
  return hydrate(wire, catalog, session) as View<K>;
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
} {
  if (!(error instanceof BackendError)) throw error;
  return {
    message: error.message,
    issues: error.issues.map((issue) =>
      issue.concept ? `${issue.concept}: ${issue.message}` : issue.message,
    ),
  };
}
