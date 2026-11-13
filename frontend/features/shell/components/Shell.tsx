"use client";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { ADD_FILTER, selectionQuery } from "@/features/filters";
import { href } from "@/lib/api";
import { CohortSelector } from "./CohortSelector";
import { Lookup } from "./Lookup";
import { ShellContext, type Chrome } from "./ShellContext";
import styles from "./Shell.module.css";

// Matches the drawer breakpoint in Shell.module.css.
const wideScreen = "(min-width: 901px)";

const navigation = [
  { path: "/", label: "Overview", cohortParams: true },
  { path: "/cohort", label: "Cohorts over time", cohortParams: true },
  { path: "/variables", label: "Variable guide", cohortParams: true },
  { path: "/concepts", label: "Concepts", cohortParams: false },
];

export function Shell({ children }: { children: ReactNode }) {
  const pathname = usePathname(),
    search = useSearchParams(),
    [chrome, setChrome] = useState<Chrome | null>(null),
    [sidebarSlot, setSidebarSlot] = useState<HTMLElement | null>(null),
    [drawerOpen, setDrawerOpen] = useState(false),
    [drawerPathname, setDrawerPathname] = useState(pathname),
    toggle = useRef<HTMLButtonElement>(null),
    closeButton = useRef<HTMLButtonElement>(null),
    wasOpen = useRef(false),
    // Stable while the slot is: pages republish chrome whenever they re-render,
    // so a new value on every shell render would loop.
    shell = useMemo(() => ({ publish: setChrome, sidebarSlot }), [sidebarSlot]);
  // Navigating to another path closes the drawer; filter changes (same path,
  // new query) keep it open. Reset during render so it never shows on arrival.
  if (drawerPathname !== pathname) {
    setDrawerPathname(pathname);
    setDrawerOpen(false);
  }
  const filters = chrome?.filters,
    // The selection (viewed wave and `f=` filters) follows the navigation.
    navParams = filters
      ? selectionQuery(filters.wave, search)
      : new URLSearchParams();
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
        <Link prefetch={false} className={styles.brand} href="/">
          <span className={styles.brandMark}>N</span>
          <span>
            NIDS<small>Data explorer</small>
          </span>
        </Link>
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
          <Lookup key={pathname} wave={filters?.wave ?? 4} />
        </div>
        <span className={styles.badge}>Local · read-only</span>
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
          {chrome && (
            <CohortSelector meta={chrome.meta} refresh={chrome.refresh} />
          )}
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
          {children}
          <footer>
            <span>NIDS waves 1–4 · anonymised public releases</span>
            <span>Unweighted sample descriptions · nominal monthly rand</span>
          </footer>
        </div>
      </div>
    </ShellContext>
  );
}
