"use client";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import { z } from "zod";
import {
  filterQuery,
  href,
  jsonRequest,
  mutate,
  suggestionsSchema,
  waveSchema,
  type Filters,
  type Meta,
  type Page,
  type View,
} from "@/lib/api";
import { pageRequest } from "@/lib/protocol";
import { number } from "./ui";

type LoadState<K extends Page["page"]> =
  | { kind: "loading" }
  | { kind: "ready"; view: View<K>; resource: string }
  | { kind: "error"; message: string };
// What the shell chrome needs from the loaded page view.
type Chrome = { filters: Filters; meta: Meta; refresh: () => void };
const PublishChrome = createContext<((chrome: Chrome | null) => void) | null>(
  null,
);
function Lookup({ wave }: { wave: number }) {
  const router = useRouter(),
    params = useSearchParams(),
    [kind, setKind] = useState("person"),
    [query, setQuery] = useState(""),
    [suggestions, setSuggestions] = useState<
      ReturnType<typeof suggestionsSchema.parse>
    >([]),
    [active, setActive] = useState(-1),
    [status, setStatus] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    setActive(-1);
    if (query.length < 2) {
      setSuggestions([]);
      return;
    }
    const timer = setTimeout(() => {
      void jsonRequest(
        href("/api/lookup/suggestions", new URLSearchParams(), {
          kind,
          q: query,
          wave,
        }),
        { signal: controller.signal },
      )
        .then((value) => {
          setSuggestions(suggestionsSchema.parse(value));
          setStatus("");
        })
        .catch((error) => {
          if (!controller.signal.aborted) {
            setSuggestions([]);
            setStatus(
              error instanceof Error ? error.message : "Lookup unavailable.",
            );
          }
        });
    }, 160);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [query, kind, wave]);
  function open(identifier: string) {
    if (!/^[1-9]\d*$/.test(identifier)) {
      setStatus("Enter a positive person or household ID.");
      return;
    }
    setSuggestions([]);
    setQuery("");
    router.push(
      href(
        kind === "person"
          ? `/people/${identifier}`
          : `/households/${wave}/${identifier}`,
        new URLSearchParams(params),
        { page: null, module: null, field: null, hhid: null },
      ),
    );
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (active >= 0) {
      open(String(suggestions[active]?.identifier ?? query));
      return;
    }
    // A typed ID the user did not pick from the suggestions: the backend resolves it.
    setStatus("");
    try {
      const target = z
        .object({ redirect: z.string().startsWith("/") })
        .parse(
          await jsonRequest(
            href("/api/lookup", new URLSearchParams(params), {
              kind,
              identifier: query,
              wave,
              page: null,
              module: null,
              field: null,
              hhid: null,
            }),
          ),
        );
      setSuggestions([]);
      setQuery("");
      router.push(target.redirect);
    } catch (error) {
      setStatus(error instanceof Error ? error.message : "Lookup unavailable.");
    }
  }
  return (
    <div className="lookup-strip">
      <form className="lookup-form" onSubmit={submit}>
        <label>
          <span className="sr-only">Look up</span>
          <select
            aria-label="Look up"
            value={kind}
            onChange={(event) => setKind(event.target.value)}
          >
            <option value="person">Person ID</option>
            <option value="household">Household ID</option>
          </select>
        </label>
        <div className="lookup-input">
          <label className="sr-only" htmlFor="lookup-id">
            Person or household ID
          </label>
          <input
            id="lookup-id"
            role="combobox"
            aria-controls="lookup-options"
            aria-expanded={suggestions.length > 0}
            aria-autocomplete="list"
            aria-activedescendant={active >= 0 ? `lookup-${active}` : undefined}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown") {
                event.preventDefault();
                setActive((index) =>
                  Math.min(index + 1, suggestions.length - 1),
                );
              }
              if (event.key === "ArrowUp") {
                event.preventDefault();
                setActive((index) => Math.max(index - 1, 0));
              }
              if (event.key === "Escape") setSuggestions([]);
            }}
            inputMode="numeric"
            maxLength={16}
            pattern="[0-9]+"
            placeholder="Enter an ID"
            required
            autoComplete="off"
          />
          {suggestions.length > 0 && (
            <ul id="lookup-options" role="listbox" className="lookup-options">
              {suggestions.map((item, index) => (
                <li
                  key={item.identifier}
                  role="option"
                  id={`lookup-${index}`}
                  aria-selected={index === active}
                >
                  <button
                    type="button"
                    onClick={() => open(String(item.identifier))}
                  >
                    <strong>
                      {kind === "person" ? "Person" : "Household"}{" "}
                      {item.identifier}
                    </strong>
                    <small>{item.detail}</small>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        <button>Open record</button>
        <span className="lookup-hint">
          Type 2+ digits. Household lookup uses wave {wave}.
        </span>
        <span role="status">{status}</span>
      </form>
    </div>
  );
}
export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname(),
    router = useRouter(),
    [chrome, setChrome] = useState<Chrome | null>(null),
    // Stamped with its path: a new route starts without the old error.
    [actionError, setActionError] = useState({ pathname: "", message: "" });
  const filters = chrome?.filters,
    meta = chrome?.meta,
    navParams = filters ? filterQuery(filters) : new URLSearchParams();
  async function activate(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setActionError({ pathname, message: "" });
    try {
      const form = new FormData(event.currentTarget);
      form.set("return_to", pathname);
      const target = await mutate("/saved-cohorts/activate", form);
      chrome?.refresh();
      router.push(target);
    } catch (error) {
      setActionError({
        pathname,
        message:
          error instanceof Error ? error.message : "Could not change cohort.",
      });
    }
  }
  const shownError =
    actionError.pathname === pathname ? actionError.message : "";
  return (
    <>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <header className="site-header">
        <div className="header-inner">
          <Link prefetch={false} className="brand" href="/">
            <span className="brand-mark">N</span>
            <span>
              NIDS<small>Data explorer</small>
            </span>
          </Link>
          <nav aria-label="Main navigation">
            <Link
              prefetch={false}
              aria-current={pathname === "/" ? "page" : undefined}
              href={href("/", navParams)}
            >
              Overview
            </Link>
            <Link
              prefetch={false}
              aria-current={pathname === "/cohort" ? "page" : undefined}
              href={href("/cohort", navParams)}
            >
              Cohorts over time
            </Link>
            <Link
              prefetch={false}
              aria-current={pathname === "/variables" ? "page" : undefined}
              href={href("/variables", navParams)}
            >
              Variable guide
            </Link>
          </nav>
          <span className="local-badge">Local · read-only</span>
        </div>
      </header>
      {/* Keyed so each route starts with a fresh lookup, as before. */}
      <Lookup key={pathname} wave={filters?.wave ?? 4} />
      {meta && (
        <div className="saved-scope">
          <form onSubmit={activate}>
            <label>
              Active cohort
              <select
                name="cohort_id"
                onChange={(event) => event.currentTarget.form?.requestSubmit()}
                defaultValue={meta.active_cohort?.identifier ?? ""}
                key={meta.active_cohort?.identifier ?? ""}
              >
                <option value="">Entire dataset</option>
                {meta.saved_cohorts.map((saved) => (
                  <option key={saved.identifier} value={saved.identifier}>
                    {saved.name} · {number(saved.count)} people
                  </option>
                ))}
              </select>
            </label>
            <button>Use cohort</button>
            <Link prefetch={false} href="/saved-cohorts">
              Manage saved cohorts
            </Link>
          </form>
          {meta.active_cohort && (
            <p>
              {meta.active_cohort.name} · {number(meta.active_cohort.count)}{" "}
              fixed people
            </p>
          )}
          {shownError && <p role="alert">{shownError}</p>}
        </div>
      )}
      <PublishChrome value={setChrome}>{children}</PublishChrome>
      <footer>
        <span>NIDS waves 1–4 · anonymised public releases</span>
        <span>Unweighted sample descriptions · nominal monthly rand</span>
      </footer>
    </>
  );
}
export function ExplorerPage<K extends Page["page"]>({
  page,
  localParams = [],
  children,
}: {
  page: K;
  // Query parameters the view applies to already-loaded data without refetching.
  localParams?: ReadonlyArray<string>;
  children: (view: View<K>, refresh: () => void) => ReactNode;
}) {
  const publish = useContext(PublishChrome);
  if (!publish) throw new Error("ExplorerPage must render inside Shell.");
  const pathname = usePathname(),
    search = useSearchParams(),
    [state, setState] = useState<LoadState<K>>({ kind: "loading" }),
    [revision, setRevision] = useState(0),
    [updateError, setUpdateError] = useState(""),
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
              : "Could not load this view.";
          setUpdateError(message);
          setState((current) =>
            current.kind === "ready" &&
            current.resource.split("?")[0] === resource.split("?")[0]
              ? current
              : { kind: "error", message },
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
        <button onClick={refresh}>Try again</button>{" "}
        <Link prefetch={false} href="/">
          Back to overview
        </Link>
      </section>
    );
  else content = children(state.view, refresh);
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
          {updateError} The last valid selection is still displayed.
        </p>
      )}
      {content}
    </main>
  );
}
