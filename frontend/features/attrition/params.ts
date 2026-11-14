// The attrition page's state in the URL (docs/design/phase7.md §3.3):
//   at=<wave>   the wave the people are followed to; 4 is the default
//   a=<concept> repeatable: the baseline concepts compared; the API's
//               defaults when absent
//   weights=cs  survey weights (docs/design/phase7.md §2.5): the same query
//               key every page carries; absent is unweighted
// Defaults are never written. Everything else in the URL (wave, f=, cohort,
// vs) is the cohort and is kept.

export type AttritionParams = {
  // null: the default, wave 4.
  at: number | null;
  // Empty: the API's default concepts.
  a: string[];
  // null: unweighted. Kept as written ("cs" or "panel"), so the API can say
  // what a weight cannot describe: attrition accepts cs only.
  weights: string | null;
};

export const DEFAULT_AT = 4;
const NAMES = ["at", "a", "weights"] as const;

// The attrition parameters of a page URL. `at` is kept as written when it is a
// number, so the API can say what is wrong with it.
export function readAttritionParams(search: URLSearchParams): AttritionParams {
  const at = search.get("at"),
    weights = search.get("weights");
  return {
    at: at !== null && /^\d+$/.test(at) ? Number(at) : null,
    a: search.getAll("a").filter((key) => key !== ""),
    weights: weights ? weights : null,
  };
}

// `search` holding exactly `params`; defaults are left out, the cohort kept.
export function writeAttritionParams(
  search: URLSearchParams,
  params: AttritionParams,
): URLSearchParams {
  const query = new URLSearchParams(search);
  for (const name of NAMES) query.delete(name);
  if (params.at !== null && params.at !== DEFAULT_AT) query.set("at", String(params.at));
  for (const key of params.a) query.append("a", key);
  if (params.weights !== null) query.set("weights", params.weights);
  return query;
}

// An attrition page href: `search` with `changes` applied. Pass the cohort's
// selection (`selectionQuery`) to open the page for a cohort, or the page's own
// search to change one of its parameters.
export function attritionHref(
  search: URLSearchParams,
  changes: Partial<AttritionParams> = {},
): string {
  const query = writeAttritionParams(search, { ...readAttritionParams(search), ...changes });
  return query.size ? `/attrition?${query}` : "/attrition";
}

// What the API reads: the cohort part of the URL, with `at` and `a` as given.
export function backendQuery(
  search: URLSearchParams,
  params: AttritionParams,
): URLSearchParams {
  const query = new URLSearchParams(search);
  for (const name of NAMES) query.delete(name);
  if (params.at !== null) query.set("at", String(params.at));
  for (const key of params.a) query.append("a", key);
  if (params.weights !== null) query.set("weights", params.weights);
  return query;
}
