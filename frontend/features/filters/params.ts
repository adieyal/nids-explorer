// The filters' part of the URL: repeated `f=` parameters, ANDed (docs/adr/0004).

import { readScope, withScope } from "@/lib/scope";

const FILTER = "f";
// `add=<concept>` asks the overview to open a new filter for the concept.
export const ADD_FILTER = "add";

// Filter parameters from before `f=`. The backend still accepts them and
// answers with their canonical `f=` form; the frontend never writes them and
// only removes them when it writes that form.
const LEGACY_FILTERS = [
  "gender",
  "employment",
  "outcome",
  "age_min",
  "age_max",
  "size_min",
  "size_max",
  "income_min",
  "income_max",
];

export function filterTexts(search: URLSearchParams): string[] {
  return search.getAll(FILTER);
}

export function hasLegacyFilters(search: URLSearchParams): boolean {
  return LEGACY_FILTERS.some((name) => search.has(name));
}

// The selection carried to another view: the cohort scope, the viewed wave
// and the filters.
export function selectionQuery(wave: number, search: URLSearchParams) {
  const query = withScope(new URLSearchParams({ wave: String(wave) }), readScope(search));
  for (const text of filterTexts(search)) query.append(FILTER, text);
  return query;
}


// `search` holding exactly `filters` as its filters, legacy parameters
// removed; the page is kept because the selection is the same.
export function canonicalQuery(
  search: URLSearchParams,
  filters: readonly string[],
) {
  const query = new URLSearchParams(search);
  for (const name of [FILTER, ...LEGACY_FILTERS]) query.delete(name);
  for (const text of filters) query.append(FILTER, text);
  return query;
}

// `search` with its filters replaced by `filters` (legacy parameters removed),
// back on the first page.
export function withFilters(
  search: URLSearchParams,
  filters: readonly string[],
) {
  const query = canonicalQuery(search, filters);
  query.delete("page");
  return query;
}

// `search` with no filters at all, back on the first page.
export function withoutFilters(search: URLSearchParams) {
  return withFilters(search, []);
}

// The overview query that opens a new filter on `concept`, added to `base`.
export function addFilterQuery(concept: string, base = new URLSearchParams()) {
  const query = new URLSearchParams(base);
  query.set(ADD_FILTER, concept);
  return query;
}

// `search` without the request to open a filter.
export function withoutAdd(search: URLSearchParams) {
  const query = new URLSearchParams(search);
  query.delete(ADD_FILTER);
  return query;
}
