"use client";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
import { useReportBusy, useShellSession } from "@/features/shell";
import {
  RequestError,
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
  const reportBusy = useReportBusy(),
    session = useShellSession(),
    // A saved or activated cohort re-renders the shell's session: refetch.
    sessionKey = `${session.revision}:${session.active_cohort?.identifier ?? ""}`;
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
  // "/api", not "/api/", for the overview: Next redirects a trailing slash.
  const apiPath = "/api" + (pathname === "/" ? "" : pathname);
  const resource = apiPath + (query.size ? "?" + query.toString() : "");
  const initialRequest = useRef("");
  initialRequest.current =
    apiPath + (search.size ? "?" + search.toString() : "");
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
  }, [resource, revision, page, sessionKey]);
  const view = state.kind === "ready" ? state.view : null;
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
      state.resource.split("?")[0] !== apiPath ||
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
        <Link href="/">
          Back to overview
        </Link>
      </section>
    );
  else
    content = children(state.view, refresh, {
      current: state.resource === resource,
      issues,
    });
  const busy =
    pending ||
    state.kind === "loading" ||
    (state.kind === "ready" && state.resource !== resource && !updateError);
  useEffect(() => {
    reportBusy(busy);
  }, [reportBusy, busy]);
  useEffect(() => () => reportBusy(false), [reportBusy]);
  return (
    <>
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
    </>
  );
}
