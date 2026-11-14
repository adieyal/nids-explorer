"use client";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  useTransition,
  type ReactNode,
} from "react";
import { ADD_FILTER, selectionQuery } from "@/features/filters";
import { refresh } from "@/lib/actions";
import { href } from "@/lib/api";
import { scopeQuery } from "@/lib/scope";
import { NavigationPending, ProgressBar } from "@/ui";
import { Lookup } from "./Lookup";
import { ShellContext, type NavigateOptions } from "./ShellContext";
import styles from "./Shell.module.css";

// Matches the drawer breakpoint in Shell.module.css.
const wideScreen = "(min-width: 901px)";

// Tasks, then reference material, then saved work (design audit §3.2).
// `cohortParams` links carry the URL's selection (viewed wave and filters);
// every link carries its cohort scope (ADR 0010).
const navigation = [
  {
    group: "Explore",
    links: [
      { path: "/", label: "Overview", cohortParams: true },
      { path: "/cohort", label: "Cohorts", cohortParams: true },
      { path: "/attrition", label: "Attrition", cohortParams: true },
      { path: "/rules", label: "Rules", cohortParams: true },
    ],
  },
  {
    group: "Reference",
    links: [
      { path: "/variables", label: "Variables", cohortParams: true },
      { path: "/concepts", label: "Concepts", cohortParams: false },
      { path: "/quality", label: "Data checks", cohortParams: true },
    ],
  },
  {
    group: "Saved",
    links: [
      { path: "/cohorts", label: "Saved cohorts", cohortParams: false },
      { path: "/views", label: "Saved views", cohortParams: false },
    ],
  },
];

// Routes that show the cohort rail: the pages whose numbers depend on the
// active cohort and its filters. Every other route runs full width.
const railRoutes = new Set(["/", "/cohort", "/attrition"]);

// The viewed wave: a household page's path wave, else the URL's `wave`, else
// the API's default, wave 4.
function viewedWave(pathname: string, search: URLSearchParams) {
  const wave =
    /^\/households\/([1-4])\//.exec(pathname)?.[1] ?? search.get("wave");
  return wave && /^[1-4]$/.test(wave) ? Number(wave) : 4;
}

type Panel = "rail" | "menu" | "search" | null;

// `cohortPanel` heads the rail: the cohort scope, read from the URL, with the
// saved cohorts the root layout fetched (a mutation's revalidation refetches
// them).
export function Shell({
  cohortPanel,
  children,
}: {
  cohortPanel: ReactNode;
  children: ReactNode;
}) {
  const pathname = usePathname(),
    search = useSearchParams(),
    router = useRouter(),
    [pending, startTransition] = useTransition(),
    [sidebarSlot, setSidebarSlot] = useState<HTMLElement | null>(null),
    // The one narrow-screen panel that is open: the rail drawer, the menu or
    // the lookup.
    [panel, setPanel] = useState<Panel>(null),
    [panelPathname, setPanelPathname] = useState(pathname),
    filtersToggle = useRef<HTMLButtonElement>(null),
    closeButton = useRef<HTMLButtonElement>(null),
    wasOpen = useRef(false);
  const navigate = useCallback(
    (
      target: string,
      { scroll = true, replace = false, refresh: again = false }: NavigateOptions = {},
    ) =>
      startTransition(async () => {
        if (again) await refresh();
        startTransition(() =>
          replace
            ? router.replace(target, { scroll })
            : router.push(target, { scroll }),
        );
      }),
    [router],
  );
  const shell = useMemo(
    () => ({ navigate, sidebarSlot }),
    [navigate, sidebarSlot],
  );
  // Navigating to another path closes any panel; filter changes (same path,
  // new query) keep the drawer open. Reset during render so it never shows on
  // arrival.
  if (panelPathname !== pathname) {
    setPanelPathname(pathname);
    setPanel(null);
  }
  const rail = railRoutes.has(pathname),
    drawerOpen = rail && panel === "rail",
    // Concepts are not scoped to a cohort, so their links drop the selection
    // but keep the cohort scope.
    scoped = !/^\/(concepts|design)(\/|$)/.test(pathname),
    wave = viewedWave(pathname, search),
    scope = scopeQuery(search),
    navParams = scoped ? selectionQuery(wave, search) : scope,
    filterCount = search.getAll("f").filter(Boolean).length;
  useEffect(() => {
    const query = matchMedia(wideScreen);
    const close = () => {
      if (query.matches) setPanel(null);
    };
    query.addEventListener("change", close);
    return () => query.removeEventListener("change", close);
  }, []);
  // `add=` opens a new filter's editor in the rail, so a narrow screen shows
  // the drawer.
  const adding = search.get(ADD_FILTER);
  useEffect(() => {
    if (adding && !matchMedia(wideScreen).matches) setPanel("rail");
  }, [adding]);
  useEffect(() => {
    // Escape closes the open panel. Cmd/Ctrl+K opens the lookup.
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") setPanel(null);
      if (event.key.toLowerCase() === "k" && (event.metaKey || event.ctrlKey)) {
        event.preventDefault();
        setPanel("search");
        document.getElementById("lookup-id")?.focus();
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  useEffect(() => {
    if (panel === "search") document.getElementById("lookup-id")?.focus();
  }, [panel]);
  useEffect(() => {
    if (drawerOpen) closeButton.current?.focus();
    else if (wasOpen.current && !matchMedia(wideScreen).matches)
      filtersToggle.current?.focus();
    wasOpen.current = drawerOpen;
  }, [drawerOpen]);
  const toggle = (which: Exclude<Panel, null>) =>
    setPanel((open) => (open === which ? null : which));
  return (
    <ShellContext value={shell}>
      <NavigationPending value={pending}>
        <a className={styles.skip} href="#main">
          Skip to content
        </a>
        <header className={styles.topbar} inert={drawerOpen}>
          <Link className={styles.brand} href={href("/", scope)}>
            <span className={styles.brandMark} aria-hidden="true">
              <i />
              <i />
              <i />
              <i />
            </span>
            <span>NIDS explorer</span>
          </Link>
          {/* Not prefetched: the links follow the URL's selection, so local
              changes (the household story's wave) would refetch each one. */}
          <nav
            id="shell-menu"
            className={styles.nav}
            aria-label="Main navigation"
            data-open={panel === "menu"}
          >
            {navigation.map(({ group, links }) => (
              <ul key={group} className={styles.group} aria-label={group}>
                {links.map(({ path, label, cohortParams }) => (
                  <li key={path}>
                    <Link
                      prefetch={false}
                      aria-current={
                        pathname === path ||
                        (path !== "/" && pathname.startsWith(path + "/"))
                          ? "page"
                          : undefined
                      }
                      href={href(path, cohortParams ? navParams : scope)}
                    >
                      {label}
                    </Link>
                  </li>
                ))}
              </ul>
            ))}
          </nav>
          <div
            id="shell-search"
            className={styles.search}
            data-open={panel === "search"}
          >
            {/* Keyed so each route starts with a fresh lookup, as before. */}
            <Lookup key={pathname} wave={wave} />
          </div>
          <div className={styles.compact}>
            {rail && (
              <button
                ref={filtersToggle}
                type="button"
                className={styles.iconButton}
                aria-controls="shell-sidebar"
                aria-expanded={drawerOpen}
                onClick={() => toggle("rail")}
              >
                Filters{filterCount > 0 && <span className={styles.count}>{filterCount}</span>}
              </button>
            )}
            <button
              type="button"
              className={styles.iconButton}
              aria-controls="shell-search"
              aria-expanded={panel === "search"}
              aria-label="Find a person or household"
              onClick={() => toggle("search")}
            >
              <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
                <circle cx="8.5" cy="8.5" r="5.5" fill="none" stroke="currentColor" strokeWidth="2" />
                <path d="M13 13l4.5 4.5" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
              </svg>
            </button>
            <button
              type="button"
              className={styles.iconButton}
              aria-controls="shell-menu"
              aria-expanded={panel === "menu"}
              aria-label="Menu"
              onClick={() => toggle("menu")}
            >
              <svg viewBox="0 0 20 20" width="18" height="18" aria-hidden="true">
                <path d="M3 5h14M3 10h14M3 15h14" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
              </svg>
            </button>
          </div>
          <ProgressBar />
        </header>
        <div className={styles.body} data-rail={rail}>
          {rail && (
            <aside
              id="shell-sidebar"
              className={styles.sidebar}
              data-open={drawerOpen}
              aria-label="Cohort"
            >
              <div className={styles.drawerHead}>
                <h2>Cohort</h2>
                <button
                  ref={closeButton}
                  type="button"
                  className={styles.iconButton}
                  onClick={() => setPanel(null)}
                >
                  Close
                </button>
              </div>
              {cohortPanel}
              <div ref={setSidebarSlot} className={styles.slot} />
            </aside>
          )}
          {drawerOpen && (
            <div
              className={styles.backdrop}
              aria-hidden="true"
              onClick={() => setPanel(null)}
            />
          )}
          <div className={styles.content} inert={drawerOpen}>
            <main
              id="main"
              tabIndex={-1}
              className={styles.main}
              aria-busy={pending}
              data-pending={pending}
            >
              {children}
            </main>
            <footer className={styles.footer}>
              <span>NIDS waves 1–4 · anonymised public releases · local, read-only</span>
              <span>Unweighted sample descriptions · nominal monthly rand</span>
            </footer>
          </div>
        </div>
      </NavigationPending>
    </ShellContext>
  );
}
