import { Button } from "@/ui";
import type { CohortProblemInfo } from "../api";
import styles from "./Cohorts.module.css";

// What a cohort-scoped view shows instead of its data when its cohort does not
// exist (404) or its rule no longer validates (409): never the entire dataset
// (ADR 0009). The repair panel lists the issues and links to the editor and the
// versions. `clearHref` is the same page without the cohort, when the caller
// has one.
export function CohortProblem({
  problem,
  clearHref,
}: {
  problem: CohortProblemInfo;
  clearHref?: string;
}) {
  if (problem.code === "cohort_not_found")
    return (
      <section className={styles.problem} role="alert" aria-labelledby="cohort-problem">
        <h2 id="cohort-problem">This cohort no longer exists</h2>
        <p>
          The link names a cohort{problem.id ? ` (${problem.id})` : ""} that was
          deleted or never saved. Nothing is shown in its place.
        </p>
        <div className={styles.actions}>
          {clearHref && <Button href={clearHref}>Show the entire dataset</Button>}
          <Button href="/cohorts" variant="ghost">
            Saved cohorts
          </Button>
        </div>
      </section>
    );
  const { cohort, issues } = problem,
    detail = `/cohorts/${encodeURIComponent(cohort.id)}`;
  return (
    <section className={styles.problem} role="alert" aria-labelledby="cohort-problem">
      <h2 id="cohort-problem">“{cohort.name}” needs repair</h2>
      <p>
        Its rule no longer matches the survey’s concepts, so it selects no one
        for now. Nothing is shown in its place. Fix the rule, or restore a
        version that still works.
      </p>
      {issues.length ? (
        <ul className={styles.issues}>
          {issues.map((issue, index) => (
            <li key={index}>
              {issue.concept ? <code>{issue.concept}</code> : null}
              {issue.concept ? ": " : ""}
              {issue.message}
            </li>
          ))}
        </ul>
      ) : null}
      <div className={styles.actions}>
        <Button href={`${detail}/edit`} variant="primary">
          Repair the rule
        </Button>
        <Button href={`${detail}#versions`}>Versions</Button>
        {clearHref && (
          <Button href={clearHref} variant="ghost">
            Show the entire dataset
          </Button>
        )}
      </div>
    </section>
  );
}
