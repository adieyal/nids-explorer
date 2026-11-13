// The filters' part of the URL: repeated `f=` parameters, ANDed (docs/adr/0004).

const FILTER = "f";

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

// The selection carried to another view: the viewed wave and the filters.
export function selectionQuery(wave: number, search: URLSearchParams) {
  const query = new URLSearchParams({ wave: String(wave) });
  for (const text of filterTexts(search)) query.append(FILTER, text);
  return query;
}

// `search` with its filters replaced by `filters`, back on the first page.
export function withFilters(
  search: URLSearchParams,
  filters: readonly string[],
) {
  const query = new URLSearchParams(search);
  query.delete(FILTER);
  query.delete("page");
  for (const text of filters) query.append(FILTER, text);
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

// `search` with no filters at all, back on the first page.
export function withoutFilters(search: URLSearchParams) {
  const query = canonicalQuery(search, []);
  query.delete("page");
  return query;
}
