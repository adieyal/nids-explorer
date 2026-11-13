// The overview's charts in the URL: repeated `c=` parameters, each
// `<concept>` (one wave's distribution), `<concept>:waves` (the concept across
// the four waves), `<concept>:by=<concept>` (a crosstab) or
// `<concept>:by=<concept>:pct=row|col|total` (a crosstab with its percentage
// basis, row by default). Without any `c=`, the overview shows DEFAULT_CHARTS
// without writing them; the first change writes the full list. A single empty
// `c=` means no charts at all. explorer/modules/views/domain/charts.py mirrors
// this codec; both run tests/fixtures/chart_syntax_cases.json.

const CHART = "c";
const SPLIT = "by=";
const WAVES = "waves";
const BASIS = "pct=";

export type Basis = "row" | "col" | "total";
const BASES: readonly Basis[] = ["row", "col", "total"];

export type ChartSpec = {
  concept: string;
  by: string | null;
  waves: boolean;
  pct: Basis | null;
};

export const DEFAULT_CHARTS: readonly string[] = [
  "age",
  "gender",
  "employment_status",
  "interview_outcome",
  "household_residents",
  "household_income",
];

const spec = (concept: string, parts: Partial<ChartSpec> = {}): ChartSpec => ({
  concept,
  by: null,
  waves: false,
  pct: null,
  ...parts,
});

// A chart parameter's parts, or null when it is in none of the forms.
export function parseChart(text: string): ChartSpec | null {
  const [concept = "", ...rest] = text.split(":");
  if (!concept) return null;
  if (!rest.length) return spec(concept);
  if (rest.length === 1 && rest[0] === WAVES) return spec(concept, { waves: true });
  const [split = "", ...options] = rest;
  if (!split.startsWith(SPLIT) || split.length === SPLIT.length || options.length > 1)
    return null;
  const by = split.slice(SPLIT.length);
  if (!options.length) return spec(concept, { by });
  const option = options[0] ?? "",
    pct = BASES.find((basis) => option === BASIS + basis);
  return pct ? spec(concept, { by, pct }) : null;
}

export function formatChart({ concept, by, waves, pct }: ChartSpec): string {
  if (waves) return `${concept}:${WAVES}`;
  if (!by) return concept;
  return `${concept}:${SPLIT}${by}` + (pct ? `:${BASIS}${pct}` : "");
}

// The data a chart needs: the percentage basis is applied in the browser, so
// charts that differ only in `pct` share their data.
export function dataText(chart: ChartSpec): string {
  return formatChart({ ...chart, pct: null });
}

// The chart parameters to show, in order: the URL's, or the defaults.
export function chartTexts(search: URLSearchParams): string[] {
  const texts = search.getAll(CHART);
  return texts.length
    ? texts.filter((text) => text !== "")
    : [...DEFAULT_CHARTS];
}

// `search` holding exactly `texts` as its charts; everything else is kept.
export function withCharts(
  search: URLSearchParams,
  texts: readonly string[],
): URLSearchParams {
  const query = new URLSearchParams(search);
  query.delete(CHART);
  if (!texts.length) query.append(CHART, "");
  for (const text of texts) query.append(CHART, text);
  return query;
}
