"use client";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useNavigate } from "@/features/shell";
import { href } from "@/lib/api";
import { readScope, withScope, type Scope } from "@/lib/scope";
import { Select } from "@/ui";
import { formatNumber } from "@/ui/format";
import type { CohortSummary } from "../api";
import styles from "./CohortPanel.module.css";

// The cohort rail's head (docs/design/phase4.md §8.2): the page's scope, read
// from the URL, and the selects that change it. It always names the scope,
// "Entire dataset" included, since a link that dropped `cohort=` would
// otherwise show everyone silently (§11). `cohorts` is the saved list, read by
// the root layout and refreshed by every cohort mutation.
export function CohortPanel({ cohorts }: { cohorts: CohortSummary[] }) {
  const pathname = usePathname(),
    search = useSearchParams(),
    navigate = useNavigate(),
    scope = readScope(search),
    byId = new Map(cohorts.map((cohort) => [cohort.id, cohort])),
    active = scope.cohort ? byId.get(scope.cohort) : undefined,
    versus = scope.vs ? byId.get(scope.vs) : undefined;
  // A new scope starts on the first page, with no transition selected.
  const go = (next: Scope) => {
    const query = withScope(search, next);
    for (const name of ["page", "at"]) query.delete(name);
    navigate(href(pathname, query), { scroll: false });
  };
  const options = cohorts.map((cohort) => (
    <option key={cohort.id} value={cohort.id}>
      {cohort.name}
      {cohort.status === "invalid" ? " (needs repair)" : ""}
    </option>
  ));
  return (
    <section className={styles.cohort} aria-label="Cohort in scope">
      <label className={styles.label} htmlFor="active-cohort">
        Cohort
      </label>
      <Select
        id="active-cohort"
        className={styles.select}
        value={scope.cohort ?? ""}
        onChange={(event) => go({ ...scope, cohort: event.currentTarget.value || null })}
      >
        <option value="">Entire dataset</option>
        {scope.cohort && !active && <option value={scope.cohort}>Unknown cohort</option>}
        {options}
      </Select>
      <p className={styles.note}>{describe(scope.cohort, active)}</p>
      <p className={styles.links}>
        {active && (
          <Link href={`/cohorts/${encodeURIComponent(active.id)}`}>
            {active.status === "invalid" ? "Repair" : "Details"}
          </Link>
        )}
        <Link href="/cohorts">Saved cohorts</Link>
      </p>
      <div className={styles.compare}>
        <label className={styles.label} htmlFor="compare-cohort">
          Compare with
        </label>
        <Select
          id="compare-cohort"
          className={styles.compareSelect}
          value={scope.vs ?? ""}
          onChange={(event) => go({ ...scope, vs: event.currentTarget.value || null })}
        >
          <option value="">No comparison</option>
          {scope.vs && !versus && <option value={scope.vs}>Unknown cohort</option>}
          {options}
        </Select>
        {scope.vs && <p className={styles.note}>{describe(scope.vs, versus)}</p>}
      </div>
    </section>
  );
}

// One line on what the scope holds.
function describe(id: string | null, cohort: CohortSummary | undefined) {
  if (!id) return "Everyone in the four waves";
  if (!cohort) return "No saved cohort has this id; nothing is shown in its place.";
  if (cohort.status === "invalid")
    return (
      <>
        <span className={styles.status}>Needs repair</span>
        Its rule no longer validates.
      </>
    );
  return cohort.kind === "dynamic"
    ? `Dynamic · its rule re-applied in wave ${cohort.wave}`
    : `Snapshot · ${cohort.count === null ? "fixed people" : `${formatNumber(cohort.count)} fixed people`} from wave ${cohort.wave}`;
}
