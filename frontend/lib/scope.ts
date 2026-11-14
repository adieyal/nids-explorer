// The cohort scope of a URL (docs/design/phase4.md §8.1, ADR 0010): the active
// cohort, `cohort=<id>`, and the cohort it is compared with, `vs=<id>`. No
// `cohort` means the entire dataset. Every internal link builder carries both,
// and the survey weights, `weights=cs|panel` (docs/design/phase7.md §2.6); no
// `weights` means unweighted.

export const COHORT = "cohort",
  VERSUS = "vs",
  WEIGHTS = "weights";

export type WeightKind = "cs" | "panel";
const WEIGHT_KINDS: readonly string[] = ["cs", "panel"];

// `weights` is optional so a link built from scratch (a cohort's own page) need
// not name it; readScope always reads it.
export type Scope = {
  cohort: string | null;
  vs: string | null;
  weights?: WeightKind | null;
};

type Search = URLSearchParams | Record<string, string | string[] | undefined>;

// A parameter's first value; an empty value means none.
function first(search: Search, name: string): string | null {
  const value =
    search instanceof URLSearchParams
      ? search.get(name)
      : [search[name] ?? []].flat()[0];
  return value ? value : null;
}

export function readScope(search: Search): Required<Scope> {
  const weights = first(search, WEIGHTS);
  return {
    cohort: first(search, COHORT),
    vs: first(search, VERSUS),
    // Any other value is not a weighting; the API rejects it where it is read.
    weights: weights && WEIGHT_KINDS.includes(weights) ? (weights as WeightKind) : null,
  };
}

// A copy of `target` holding exactly `scope`: each parameter set when given,
// removed when not.
export function withScope(target: URLSearchParams, scope: Scope): URLSearchParams {
  const query = new URLSearchParams(target);
  for (const [name, value] of [
    [COHORT, scope.cohort],
    [VERSUS, scope.vs],
    [WEIGHTS, scope.weights],
  ] as const)
    if (value) query.set(name, value);
    else query.delete(name);
  return query;
}

// Only the scope of `search`: the query for a link that carries nothing else.
export function scopeQuery(search: Search): URLSearchParams {
  return withScope(new URLSearchParams(), readScope(search));
}
