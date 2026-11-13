import { z } from "zod";
import { issueSchema, type Issue } from "@/lib/api";
import { backendJson } from "@/lib/backend";

// Saved views (docs/design/phase4.md §4, §7.5): a named list of one page's
// view parameters. For the overview those are `wave` and `c`; a view never
// holds the cohort scope or the filters, so it applies to any of them.

export const viewSchema = z.object({
  id: z.string(),
  name: z.string(),
  page: z.enum(["overview", "transitions"]),
  params: z.array(z.tuple([z.string(), z.string()])),
  // A view with issues is still listed and applicable; its charts show
  // their own errors.
  issues: z.array(issueSchema),
  updated: z.string(),
});
const listSchema = z.object({ views: z.array(viewSchema) });

export type SavedView = z.infer<typeof viewSchema>;
export type Param = [string, string];

// The overview's view keys.
const KEYS = ["wave", "c"];
// The label naming the applied view; the backend ignores it.
export const VIEW = "view";

export async function listViews(): Promise<SavedView[]> {
  return (await backendJson("/views?page=overview", listSchema, { cache: "no-store" }))
    .views;
}

// The URL's view parameters, in order.
export function viewParams(search: URLSearchParams): Param[] {
  return [...search.entries()].filter(([key]) => KEYS.includes(key));
}

// The overview `search` with `view` applied: the cohort scope, the filters
// and everything else kept, the view keys replaced by the view's, back on the
// first page, and labelled `view=<id>`.
export function applyView(view: SavedView, search: URLSearchParams): URLSearchParams {
  const query = new URLSearchParams(search);
  for (const key of [...KEYS, VIEW, "page"]) query.delete(key);
  for (const [key, value] of view.params) query.append(key, value);
  query.set(VIEW, view.id);
  return query;
}

// Whether the URL's view keys differ from the view's: the same wave and the
// same charts in the same order.
export function modified(view: SavedView, search: URLSearchParams): boolean {
  const pick = (params: Param[], key: string) =>
    params.filter(([name]) => name === key).map(([, value]) => value);
  const current = viewParams(search);
  return KEYS.some(
    (key) => pick(current, key).join("\n") !== pick(view.params, key).join("\n"),
  );
}

// What a view holds, for a list: "Wave 2 · 3 charts".
export function describeView(view: SavedView): string {
  const wave = view.params.find(([key]) => key === "wave")?.[1],
    charts = view.params.filter(([key, value]) => key === "c" && value !== "").length,
    chartsText = charts === 1 ? "1 chart" : `${charts} charts`,
    parts = [wave ? `Wave ${wave}` : null, view.params.some(([key]) => key === "c") ? chartsText : null];
  return parts.filter(Boolean).join(" · ") || "No view keys";
}

// What a view action reports back to its form.
export type ViewActionState =
  | { status: "idle" }
  | { status: "done" }
  | { status: "failed"; message: string; issues: Issue[] };
