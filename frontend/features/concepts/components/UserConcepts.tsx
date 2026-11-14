import Link from "next/link";
import { href } from "@/lib/api";
import { Button } from "@/ui";
import type { UserConceptSummary } from "../api";
import { ENTITY_LABELS, KIND_LABELS } from "../labels";
import catalogue from "./ConceptCatalogue.module.css";
import styles from "./Concepts.module.css";

// "Your concepts" (docs/design/phase5.md §9.3): the user's derived concepts
// with their status and, for an invalid one, its issues. `scope` is the URL's
// cohort scope, carried by the links.
export function UserConcepts({
  concepts,
  scope,
}: {
  concepts: UserConceptSummary[];
  scope: URLSearchParams;
}) {
  return (
    <section aria-labelledby="your-concepts" className={styles.list}>
      <div className={styles.listHeader}>
        <h2 id="your-concepts">Your concepts</h2>
        <Button href={href("/concepts/new", scope)}>New concept</Button>
      </div>
      {concepts.length === 0 ? (
        <p role="status" className={styles.muted}>
          You have no concepts yet. A concept is a formula or a rule over other concepts.
        </p>
      ) : (
        <table className={catalogue.table}>
          <caption>{concepts.length} of your concepts</caption>
          <thead>
            <tr>
              <th scope="col">Concept</th>
              <th scope="col">Kind</th>
              <th scope="col">Entity</th>
              <th scope="col">Status</th>
            </tr>
          </thead>
          <tbody>
            {concepts.map((concept) => (
              <tr key={concept.key}>
                <th scope="row">
                  <Link
                    prefetch={false}
                    href={href(`/concepts/${encodeURIComponent(concept.key)}`, scope)}
                  >
                    {concept.title}
                  </Link>
                  <code className={catalogue.key}>{concept.key}</code>
                </th>
                <td data-label="Kind">
                  {concept.kind ? KIND_LABELS[concept.kind] : "None"}
                  {concept.unit && <span className={catalogue.unit}> · {concept.unit}</span>}
                </td>
                <td data-label="Entity">{concept.entity ? ENTITY_LABELS[concept.entity] : "None"}</td>
                <td data-label="Status">
                  <span className={styles.status} data-status={concept.status}>
                    {concept.status === "ok" ? "OK" : "Needs repair"}
                  </span>
                  {concept.issues.length > 0 && (
                    <ul className={styles.issueList}>
                      {concept.issues.map((issue, index) => (
                        <li key={index}>
                          {issue.concept ? `${issue.concept}: ` : ""}
                          {issue.message}
                        </li>
                      ))}
                    </ul>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
