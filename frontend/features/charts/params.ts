// The overview's charts in the URL: repeated `c=` parameters, each
// `<concept>` or `<concept>:by=<concept>` (a crosstab). Without any `c=`, the
// overview shows DEFAULT_CHARTS without writing them; the first change writes
// the full list. A single empty `c=` means no charts at all.

const CHART = "c";

export type ChartSpec = { concept: string; by: string | null };

export const DEFAULT_CHARTS: readonly string[] = [
  "age",
  "gender",
  "employment_status",
  "interview_outcome",
  "household_residents",
  "household_income",
];

// A chart parameter's concepts, or null when it is not in either form.
export function parseChart(text: string): ChartSpec | null {
  const [concept = "", ...rest] = text.split(":");
  if (!concept) return null;
  if (!rest.length) return { concept, by: null };
  const [split] = rest;
  if (rest.length === 1 && split?.startsWith("by=") && split.length > 3)
    return { concept, by: split.slice(3) };
  return null;
}

export function formatChart({ concept, by }: ChartSpec): string {
  return by ? `${concept}:by=${by}` : concept;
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
