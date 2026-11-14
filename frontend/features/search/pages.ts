// The palette's static page entries (docs/design/phase7.md §1.4). The backend
// knows nothing of them, so `matchPage` mirrors its four match classes
// (explorer/modules/search/domain/ranking.py) for these few strings.

export type PageEntry = {
  label: string;
  path: string;
  keywords: readonly string[];
};

export const pages: readonly PageEntry[] = [
  { label: "Overview", path: "/", keywords: ["home", "charts", "dashboard"] },
  {
    label: "Cohorts over time",
    path: "/cohort",
    keywords: ["trajectories", "transitions", "flows", "sankey"],
  },
  {
    label: "Attrition",
    path: "/attrition",
    keywords: ["dropout", "drop out", "retained", "follow-up"],
  },
  {
    label: "Data checks",
    path: "/quality",
    keywords: ["quality", "flags", "errors", "inconsistencies"],
  },
  {
    label: "Variables",
    path: "/variables",
    keywords: ["dictionary", "columns", "questionnaire"],
  },
  { label: "Concepts", path: "/concepts", keywords: ["catalogue", "indicators"] },
  { label: "Saved cohorts", path: "/cohorts", keywords: ["groups"] },
  { label: "Saved views", path: "/views", keywords: ["bookmarks"] },
];

// Best first, as in the backend's `MatchClass`.
export const MatchClass = {
  Exact: 0,
  Prefix: 1,
  Words: 2,
  Substring: 3,
} as const;
export type MatchClass = (typeof MatchClass)[keyof typeof MatchClass];

const normalise = (text: string) => text.toLowerCase().trim().split(/\s+/).join(" ");
const wordsOf = (text: string) => text.split(/[^\p{L}\p{N}]+/u).filter(Boolean);

function matchClass(query: string, text: string): MatchClass | null {
  const needle = normalise(query),
    hay = normalise(text);
  if (hay === needle) return MatchClass.Exact;
  if (hay.startsWith(needle)) return MatchClass.Prefix;
  const hayWords = wordsOf(hay);
  if (wordsOf(needle).every((part) => hayWords.some((word) => word.startsWith(part))))
    return MatchClass.Words;
  return hay.includes(needle) ? MatchClass.Substring : null;
}

// The best class over the entry's label and keywords. Text needs two
// characters, as in the backend; null is no match.
export function matchPage(query: string, entry: PageEntry): MatchClass | null {
  if (normalise(query).length < 2) return null;
  let best: MatchClass | null = null;
  for (const text of [entry.label, ...entry.keywords]) {
    const found = matchClass(query, text);
    if (found !== null && (best === null || found < best)) best = found;
  }
  return best;
}

// The entries to list: all of them for an empty query, else the matches,
// best class first and in listed order within a class.
export function pagesFor(query: string): PageEntry[] {
  if (!query.trim()) return [...pages];
  return pages
    .flatMap((entry, index) => {
      const found = matchPage(query, entry);
      return found === null ? [] : [{ entry, found, index }];
    })
    .sort((a, b) => a.found - b.found || a.index - b.index)
    .map(({ entry }) => entry);
}
