import { href } from "@/lib/api";
import { readScope, withScope } from "@/lib/scope";
import type { SearchGroup, SearchKind } from "./api";
import type { PageEntry } from "./pages";

// The label naming the applied saved view; the backend ignores it (the views
// feature's `VIEW`, not imported here: its index pulls server code).
const VIEW = "view";
// Where a saved view's page lives.
const VIEW_PATHS = { overview: "/", transitions: "/cohort" } as const;

// A result the palette can open: a static page or an item of a search group.
export type Target =
  | { kind: "page"; item: PageEntry }
  | {
      [K in SearchKind]: {
        kind: K;
        item: Extract<SearchGroup, { kind: K }>["items"][number];
      };
    }[SearchKind];

// The link to a result. It carries the URL's scope (the active cohort, the
// comparison and, once `lib/scope.ts` carries it, the weights) and nothing
// else: the selection of the page the palette was opened on doesn't belong to
// the record it opens.
export function hrefFor(target: Target, search: URLSearchParams): string {
  const scope = readScope(search),
    carry = () => withScope(new URLSearchParams(), scope);
  switch (target.kind) {
    case "page":
      return href(target.item.path, carry());
    case "cohort":
      // Makes it the active cohort, at its own wave.
      return href("/", withScope(new URLSearchParams(), { ...scope, cohort: target.item.id }));
    case "view": {
      const query = carry();
      for (const [key, value] of target.item.params) query.append(key, value);
      query.set(VIEW, target.item.id);
      return href(VIEW_PATHS[target.item.page], query);
    }
    case "concept":
      return href(`/concepts/${encodeURIComponent(target.item.key)}`, carry());
    case "variable": {
      // The variable's automatic concept page.
      const { module, column } = target.item;
      return href(`/concepts/${encodeURIComponent(`${module}.${column}`)}`, carry());
    }
    case "person":
      return href(`/people/${target.item.pid}`, carry());
    case "household":
      return href(`/households/${target.item.wave}/${target.item.hhid}`, carry());
  }
}
