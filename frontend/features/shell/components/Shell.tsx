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
import type { Session } from "@/lib/protocol";
import { NavigationPending, ProgressBar } from "@/ui";
import { CohortSelector } from "./CohortSelector";
import { Lookup } from "./Lookup";
import { ShellContext, type NavigateOptions } from "./ShellContext";
import styles from "./Shell.module.css";

// Matches the drawer breakpoint in Shell.module.css.
const wideScreen = "(min-width: 901px)";

const navigation = [
  { path: "/", label: "Overview", cohortParams: true },
  { path: "/cohort", label: "Cohorts over time", cohortParams: true },
  { path: "/variables", label: "Variable guide", cohortParams: true },
  { path: "/concepts", label: "Concepts", cohortParams: false },
];

// The viewed wave: a household page's path wave, else the URL's `wave`, else
// the API's default, wave 4.
function viewedWave(pathname: string, search: URLSearchParams) {
  const wave =
    /^\/households\/([1-4])\//.exec(pathname)?.[1] ?? search.get("wave");
  return wave && /^[1-4]$/.test(wave) ? Number(wave) : 4;
}

// `session` is read on the server in the root layout; a refreshing navigation
// re-renders the layout and so updates it.
export function Shell({
  session,
  children,
}: {
  session: Session;
  children: ReactNode;
}) {
  const pathname = usePathname(),
    search = useSearchParams(),
    router = useRouter(),
    [pending, startTransition] = useTransition(),
    [busy, setBusy] = useState(false),
    [sidebarSlot, setSidebarSlot] = useState<HTMLElement | null>(null),
    [drawerOpen, setDrawerOpen] = useState(false),
    [drawerPathname, setDrawerPathname] = useState(pathname),
    toggle = useRef<HTMLButtonElement>(null),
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
    () => ({ navigate, sidebarSlot, session, reportBusy: setBusy }),
    [navigate, sidebarSlot, session],
  );
  // Navigating to another path closes the drawer; filter changes (same path,
  // new query) keep it open. Reset during render so it never shows on arrival.
  if (drawerPathname !== pathname) {
    setDrawerPathname(pathname);
    setDrawerOpen(false);
  }
  // Concepts are not scoped to a cohort: no selection, no cohort selector.
  const scoped = !/^\/(concepts|design)(\/|$)/.test(pathname),
    wave = viewedWave(pathname, search),
    // The selection (viewed wave and `f=` filters) follows the navigation.
    navParams = scoped ? selectionQuery(wave, search) : new URLSearchParams();
  useEffect(() => {
    const query = matchMedia(wideScreen);
    const close = () => {
      if (query.matches) setDrawerOpen(false);
    };
    query.addEventListener("change", close);
    return () => query.removeEventListener("change", close);
  }, []);
  // `add=` opens a new filter's editor in the sidebar, so a narrow screen
  // shows the drawer.
  const adding = search.get(ADD_FILTER);
  useEffect(() => {
    if (adding && !matchMedia(wideScreen).matches) setDrawerOpen(true);
  }, [adding]);
  useEffect(() => {
    if (!drawerOpen) return;
    // The rest of the page is inert while the drawer is open, so Escape is
    // handled wherever focus is.
    const closeOnEscape = (event: KeyboardEvent) => {
      if (event.key === "Escape") setDrawerOpen(false);
    };
    document.addEventListener("keydown", closeOnEscape);
    return () => document.removeEventListener("keydown", closeOnEscape);
  }, [drawerOpen]);
  useEffect(() => {
    if (drawerOpen) closeButton.current?.focus();
    else if (wasOpen.current && !matchMedia(wideScreen).matches)
      toggle.current?.focus();
    wasOpen.current = drawerOpen;
  }, [drawerOpen]);
  return (
    <ShellContext value={shell}>
      <NavigationPending value={pending}>
        <a className={styles.skip} href="#main">
          Skip to content
        </a>
        <header className={styles.topbar} inert={drawerOpen}>
          <button
            ref={toggle}
            type="button"
            className={styles.drawerToggle}
            aria-controls="shell-sidebar"
            aria-expanded={drawerOpen}
            onClick={() => setDrawerOpen(true)}
          >
            Cohort &amp; filters
          </button>
          <Link className={styles.brand} href="/">
            <span className={styles.brandMark}>N</span>
            <span>
              NIDS<small>Data explorer</small>
            </span>
          </Link>
          {/* Not prefetched: the links follow the URL's selection, so local
              changes (the household story's wave) would refetch each one. */}
          <nav className={styles.nav} aria-label="Main navigation">
            {navigation.map(({ path, label, cohortParams }) => (
              <Link
                key={path}
                prefetch={false}
                aria-current={
                  pathname === path ||
                  (path !== "/" && pathname.startsWith(path + "/"))
                    ? "page"
                    : undefined
                }
                href={cohortParams ? href(path, navParams) : path}
              >
                {label}
              </Link>
            ))}
          </nav>
          <div className={styles.search}>
            {/* Keyed so each route starts with a fresh lookup, as before. */}
            <Lookup key={pathname} wave={wave} />
          </div>
          <span className={styles.badge}>Local · read-only</span>
          <ProgressBar />
        </header>
        <div className={styles.body}>
          <aside
            id="shell-sidebar"
            className={styles.sidebar}
            data-open={drawerOpen}
            aria-label="Cohort and filters"
          >
            <div className={styles.drawerHead}>
              <h2>Cohort and filters</h2>
              <button
                ref={closeButton}
                type="button"
                className={styles.drawerClose}
                onClick={() => setDrawerOpen(false)}
              >
                Close
              </button>
            </div>
            {scoped && <CohortSelector session={session} />}
            <div ref={setSidebarSlot} />
          </aside>
          {drawerOpen && (
            <div
              className={styles.backdrop}
              aria-hidden="true"
              onClick={() => setDrawerOpen(false)}
            />
          )}
          <div className={styles.content} inert={drawerOpen}>
            <main
              id="main"
              tabIndex={-1}
              className={styles.main}
              aria-busy={pending || busy}
              data-pending={pending}
            >
              {children}
            </main>
            <footer>
              <span>NIDS waves 1–4 · anonymised public releases</span>
              <span>Unweighted sample descriptions · nominal monthly rand</span>
            </footer>
          </div>
        </div>
      </NavigationPending>
    </ShellContext>
  );
}
