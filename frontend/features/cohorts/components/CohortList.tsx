import Link from "next/link";
import { withScope } from "@/lib/scope";
import { Button, formatNumber } from "@/ui";
import type { CohortSummary } from "../api";
import { CohortMenu } from "./CohortForms";
import styles from "./Cohorts.module.css";

// A page URL scoped to cohort `id`.
export function scopedHref(path: string, id: string): string {
  return `${path}?${withScope(new URLSearchParams(), { cohort: id, vs: null })}`;
}

export function cohortHref(id: string): string {
  return `/cohorts/${encodeURIComponent(id)}`;
}

// The saved cohorts as a table with per-row actions (design audit §3.5).
// `counts` holds each dynamic cohort's evaluated count, fetched by the page; a
// snapshot's count is in its summary.
export function CohortList({
  cohorts,
  counts,
}: {
  cohorts: CohortSummary[];
  counts: Record<string, number | null>;
}) {
  return (
    <div className={styles.scroll}>
      <table className={`${styles.table} ${styles.stack}`}>
        <caption>
          {formatNumber(cohorts.length)} saved{" "}
          {cohorts.length === 1 ? "cohort" : "cohorts"}, most recently changed
          first
        </caption>
        <thead>
          <tr>
            <th scope="col">Name</th>
            <th scope="col">Kind</th>
            <th scope="col">Wave</th>
            <th scope="col" className={styles.number}>
              People
            </th>
            <th scope="col">Changed</th>
            <th scope="col">
              <span className={styles.hidden}>Actions</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {cohorts.map((cohort) => {
            const invalid = cohort.status === "invalid",
              count = cohort.kind === "dynamic" ? counts[cohort.id] : cohort.count;
            return (
              <tr key={cohort.id}>
                <th scope="row">
                  <Link href={cohortHref(cohort.id)}>{cohort.name}</Link>
                  {invalid && <span className={styles.badge}>Needs repair</span>}
                </th>
                <td>
                  {cohort.kind === "dynamic" ? "Dynamic" : "Snapshot"}
                  <span className={styles.muted}> · v{cohort.version}</span>
                </td>
                <td>W{cohort.wave}</td>
                <td className={styles.number}>
                  {count === null || count === undefined ? "–" : formatNumber(count)}
                  <span className={styles.unit}> people</span>
                </td>
                <td>
                  <span className={styles.unit}>Changed </span>
                  {cohort.updated.slice(0, 10)}
                </td>
                <td>
                  <div className={styles.rowActions}>
                    {invalid ? (
                      <Button size="sm" variant="primary" href={`${cohortHref(cohort.id)}/edit`}>
                        Repair
                      </Button>
                    ) : (
                      <>
                        <Button size="sm" href={scopedHref("/", cohort.id)}>
                          Open
                        </Button>
                        <Button size="sm" variant="ghost" href={scopedHref("/cohort", cohort.id)}>
                          Follow
                        </Button>
                        <Button size="sm" variant="ghost" href={`${cohortHref(cohort.id)}/edit`}>
                          Edit
                        </Button>
                      </>
                    )}
                    <CohortMenu cohort={cohort} invalid={invalid} />
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
