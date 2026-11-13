import { href } from "@/lib/api";
import { COHORT, VERSUS, readScope } from "@/lib/scope";
import { Button } from "@/ui";
import type { CohortProblemInfo } from "../api";
import styles from "./Cohorts.module.css";

// The page `path` with `search`, without the cohort the problem names (the
// active one or the compared one), back on the first page.
function clearHref(problem: CohortProblemInfo, path: string, search: URLSearchParams) {
  const id = problem.code === "cohort_not_found" ? problem.id : problem.cohort.id,
    scope = readScope(search),
    query = new URLSearchParams(search);
  query.delete(scope.vs === id && scope.cohort !== id ? VERSUS : COHORT);
  for (const name of ["page", "at"]) query.delete(name);
  return href(path, query);
}

// What a cohort-scoped view shows instead of its data when its cohort does not
// exist (404) or its rule no longer validates (409): never the entire dataset
// (ADR 0009). The repair panel lists the issues and links to the editor and the
// versions. Given the page's `path` and `search`, it also offers the same page
// without that cohort.
export function CohortProblem({
  problem,
  path,
  search,
}: {
  problem: CohortProblemInfo;
  path?: string;
  search?: URLSearchParams;
}) {
  const clear = path && search ? clearHref(problem, path, search) : undefined;
  if (problem.code === "cohort_not_found")
    return (
      <section className={styles.problem} role="alert" aria-labelledby="cohort-problem">
        <h2 id="cohort-problem">This cohort no longer exists</h2>
        <p>
          The link names a cohort{problem.id ? ` (${problem.id})` : ""} that was
          deleted or never saved. Nothing is shown in its place.
        </p>
        <div className={styles.actions}>
          {clear && <Button href={clear}>Leave this cohort out</Button>}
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
        {clear && (
          <Button href={clear} variant="ghost">
            Leave this cohort out
          </Button>
        )}
      </div>
    </section>
  );
}
