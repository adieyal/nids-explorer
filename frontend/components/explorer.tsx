"use client";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { usePublishChrome } from "@/features/shell";
import {
  RequestError,
  waveSchema,
  type Issue,
  type Page,
  type View,
} from "@/lib/api";
import { pageRequest } from "@/lib/protocol";

type LoadState<K extends Page["page"]> =
  | { kind: "loading" }
  | { kind: "ready"; view: View<K>; resource: string }
  | { kind: "error"; message: string; issues: Issue[] };
// How the displayed view relates to the URL: whether it answers the current
// URL, and the backend's objections to the current URL's filters (the last
// valid view stays displayed).
export type ViewStatus = { current: boolean; issues: Issue[] };
export function ExplorerPage<K extends Page["page"]>({
  page,
  localParams = [],
  children,
}: {
  page: K;
  // Query parameters the view applies to already-loaded data without refetching.
  localParams?: ReadonlyArray<string>;
  children: (
    view: View<K>,
    refresh: () => void,
    status: ViewStatus,
  ) => ReactNode;
}) {
  const publish = usePublishChrome();
  const pathname = usePathname(),
    search = useSearchParams(),
    [state, setState] = useState<LoadState<K>>({ kind: "loading" }),
    [revision, setRevision] = useState(0),
    [updateError, setUpdateError] = useState(""),
    [issues, setIssues] = useState<Issue[]>([]),
    [pending, setPending] = useState(false);
  const query = new URLSearchParams(search);
  for (const name of localParams) query.delete(name);
  query.sort();
  const resource =
    "/api" + pathname + (query.size ? "?" + query.toString() : "");
  const initialRequest = useRef("");
  initialRequest.current =
    "/api" + pathname + (search.size ? "?" + search.toString() : "");
  const refresh = useCallback(() => setRevision((value) => value + 1), []);
  useEffect(() => {
    const controller = new AbortController();
    setPending(true);
    setUpdateError("");
    setIssues([]);
    setState((current) =>
      current.kind === "ready" &&
      current.resource.split("?")[0] === resource.split("?")[0]
        ? current
        : { kind: "loading" },
    );
    const url = initialRequest.current;
    void pageRequest(url, { signal: controller.signal })
      .then((view) => {
        if (view.page !== page)
          throw new Error(
            `Expected a ${page} view but received ${view.page}.`,
          );
        if (!controller.signal.aborted)
          setState({ kind: "ready", view: view as View<K>, resource });
      })
      .catch((error) => {
        if (!controller.signal.aborted) {
          const message =
              error instanceof Error
                ? error.message
                : "Could not load this view.",
            found = error instanceof RequestError ? error.issues : [];
          setUpdateError(message);
          setIssues(found);
          setState((current) =>
            current.kind === "ready" &&
            current.resource.split("?")[0] === resource.split("?")[0]
              ? current
              : { kind: "error", message, issues: found },
          );
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setPending(false);
      });
    return () => controller.abort();
  }, [resource, revision, page]);
  const view = state.kind === "ready" ? state.view : null,
    initialFilters = view?.data.filters,
    localWave = waveSchema.safeParse(
      Number(search.get("wave") ?? initialFilters?.wave ?? 4),
    ),
    filters =
      initialFilters && view?.page === "person_households" && localWave.success
        ? { ...initialFilters, wave: localWave.data }
        : initialFilters,
    meta = view?.meta;
  useLayoutEffect(() => {
    if (!filters || !meta) return;
    publish({ filters, meta, refresh });
    return () => publish(null);
  }, [publish, filters, meta, refresh]);
  useEffect(() => {
    const titled: Page | null = view;
    if (titled)
      document.title =
        titled.page === "person"
          ? `Person ${titled.data.pid} · NIDS explorer`
          : titled.page === "person_households"
            ? `Households across waves · Person ${titled.data.pid}`
            : titled.page === "household"
              ? `Household ${titled.data.hhid} · wave ${titled.data.wave} · NIDS explorer`
              : "NIDS · Data explorer";
  }, [view]);
  const positionedPath = useRef("");
  useEffect(() => {
    if (
      state.kind !== "ready" ||
      state.resource.split("?")[0] !== "/api" + pathname ||
      positionedPath.current === pathname
    )
      return;
    positionedPath.current = pathname;
    if (location.hash) {
      const frame = requestAnimationFrame(() =>
        document.getElementById(location.hash.slice(1))?.scrollIntoView(),
      );
      return () => cancelAnimationFrame(frame);
    }
  }, [state, pathname]);
  let content;
  if (state.kind === "loading")
    content = (
      <div role="status">
        <div className="loading-line" />
        <p>Loading this view…</p>
      </div>
    );
  else if (state.kind === "error")
    content = (
      <section className="page-error" role="alert">
        <h1>Could not open this view</h1>
        <p>{state.message}</p>
        {state.issues.length > 0 && (
          <ul>
            {state.issues.map((issue, index) => (
              <li key={index}>
                {issue.concept && <strong>{issue.concept}: </strong>}
                {issue.message}
              </li>
            ))}
          </ul>
        )}
        <button onClick={refresh}>Try again</button>{" "}
        <Link prefetch={false} href="/">
          Back to overview
        </Link>
      </section>
    );
  else
    content = children(state.view, refresh, {
      current: state.resource === resource,
      issues,
    });
  return (
    <main
      id="main"
      tabIndex={-1}
      aria-busy={
        pending ||
        state.kind === "loading" ||
        (state.kind === "ready" &&
          state.resource !== resource &&
          !updateError)
      }
    >
      {pending && state.kind === "ready" && (
        <p className="fetch-status" role="status">
          Updating selection…
        </p>
      )}
      {updateError && state.kind === "ready" && (
        <p className="page-error" role="alert">
          {issues.length
            ? "These filters could not be applied; see the filter list."
            : updateError}{" "}
          The last valid selection is still displayed.
        </p>
      )}
      {content}
    </main>
  );
}
