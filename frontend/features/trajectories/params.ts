// The cohort page's trajectory state in the URL (docs/design/phase3.md §4.1):
//   t=<concept>[:bins=fixed|baseline|wave]   the concept followed
//   view=matrix|dots                         the view; Flows (sankey) is the default
//   from=, to=                               the matrix wave pair
//   pct=col|total                            the matrix percentage basis; row is the default
//   at=<wave>:<state key>                    repeatable, ANDed: the people list
//   page=                                    the people list page
// Defaults are never written. Everything else in the URL (wave, f=, cohort) is
// the cohort and is kept.

export type TrajectoryView = "sankey" | "matrix" | "dots";
export type Binning = "fixed" | "baseline" | "wave";
export type Basis = "row" | "col" | "total";
export type ConceptParam = { concept: string; bins: Binning | null };
export type At = { wave: number; state: string };

export type TrajectoryParams = {
  // null: the default concept, not written.
  t: ConceptParam | null;
  view: TrajectoryView;
  from: number | null;
  to: number | null;
  pct: Basis;
  at: At[];
  page: number;
};

export const DEFAULT_CONCEPT = "employment_status";
export const DEFAULT_VIEW: TrajectoryView = "sankey";
export const VIEWS: readonly TrajectoryView[] = ["sankey", "matrix", "dots"];
export const BINNINGS: readonly Binning[] = ["fixed", "baseline", "wave"];
const BASES: readonly Basis[] = ["row", "col", "total"];
const NAMES = ["t", "view", "from", "to", "pct", "at", "page"] as const;
const WAVES = [1, 2, 3, 4];

const wave = (text: string | null) => {
  const n = Number(text);
  return text !== null && WAVES.includes(n) && /^\d$/.test(text) ? n : null;
};

// `<concept>[:bins=<mode>]`, or null when it is not in that form.
export function parseConcept(text: string): ConceptParam | null {
  const [concept = "", option, ...rest] = text.split(":");
  if (!concept || rest.length) return null;
  if (option === undefined) return { concept, bins: null };
  const mode = option.startsWith("bins=") ? option.slice(5) : "";
  return BINNINGS.includes(mode as Binning)
    ? { concept, bins: mode as Binning }
    : null;
}

export function formatConcept({ concept, bins }: ConceptParam): string {
  return bins ? `${concept}:bins=${bins}` : concept;
}

// `<wave>:<state key>`; the key may itself hold colons or dots ("2000..<5000").
export function parseAt(text: string): At | null {
  const colon = text.indexOf(":"),
    w = wave(text.slice(0, colon)),
    state = text.slice(colon + 1);
  return colon > 0 && w !== null && state ? { wave: w, state } : null;
}

export function formatAt({ wave, state }: At): string {
  return `${wave}:${state}`;
}

// The trajectory parameters of a cohort page URL. Unreadable values fall back
// to their defaults, except `t`, which is kept as written so the API can say
// what is wrong with it.
export function readTrajectoryParams(search: URLSearchParams): TrajectoryParams {
  const text = search.get("t"),
    view = search.get("view"),
    pct = search.get("pct"),
    page = Number(search.get("page"));
  const at: At[] = [];
  for (const item of search.getAll("at")) {
    const parsed = parseAt(item);
    if (parsed && !at.some((known) => known.wave === parsed.wave)) at.push(parsed);
  }
  return {
    t: text ? (parseConcept(text) ?? { concept: text, bins: null }) : null,
    view: VIEWS.includes(view as TrajectoryView)
      ? (view as TrajectoryView)
      : DEFAULT_VIEW,
    from: wave(search.get("from")),
    to: wave(search.get("to")),
    pct: BASES.includes(pct as Basis) ? (pct as Basis) : "row",
    at: at.sort((a, b) => a.wave - b.wave),
    page: Number.isInteger(page) && page > 1 ? page : 1,
  };
}

// `search` holding exactly `params`; defaults are left out, the cohort kept.
export function writeTrajectoryParams(
  search: URLSearchParams,
  params: TrajectoryParams,
): URLSearchParams {
  const query = new URLSearchParams(search);
  for (const name of NAMES) query.delete(name);
  if (params.t) query.set("t", formatConcept(params.t));
  if (params.view !== DEFAULT_VIEW) query.set("view", params.view);
  if (params.from !== null) query.set("from", String(params.from));
  if (params.to !== null) query.set("to", String(params.to));
  if (params.pct !== "row") query.set("pct", params.pct);
  for (const at of params.at) query.append("at", formatAt(at));
  if (params.page > 1) query.set("page", String(params.page));
  return query;
}

// A cohort page href with `changes` applied. A new concept or selection starts
// the people list again: changing `t` clears `at`, and changing `at` resets
// `page`.
export function trajectoryHref(
  search: URLSearchParams,
  changes: Partial<TrajectoryParams>,
): string {
  const current = readTrajectoryParams(search),
    next = { ...current, ...changes };
  if ("t" in changes && !("at" in changes)) next.at = [];
  if (("t" in changes || "at" in changes) && !("page" in changes)) next.page = 1;
  const query = writeTrajectoryParams(search, next).toString();
  return query ? `/cohort?${query}` : "/cohort";
}

// The cohort part of the URL, for the API: everything except the view's own
// parameters. `t` is kept.
export function backendQuery(search: URLSearchParams): URLSearchParams {
  const query = new URLSearchParams(search);
  for (const name of NAMES) if (name !== "t") query.delete(name);
  query.delete("pid");
  return query;
}

// The matrix wave pair the API picks when the URL names none: the baseline and
// the next wave (3 and 4 from a wave-4 baseline).
export function matrixPair(
  params: Pick<TrajectoryParams, "from" | "to">,
  baseline: number,
): { from: number; to: number } {
  const from = params.from ?? (baseline < 4 ? baseline : 3);
  return { from, to: params.to ?? from + 1 };
}
