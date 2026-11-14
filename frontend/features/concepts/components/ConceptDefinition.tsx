import type { UserConcept } from "../api";
import styles from "./Concepts.module.css";

// A user concept's definition (docs/design/phase5.md §9.3): its readable text
// and, when it no longer checks, why. The page header holds title, key and
// note.
export function ConceptDefinition({ concept }: { concept: UserConcept }) {
  return (
    <>
      <section aria-labelledby="definition" className={styles.section}>
        <h2 id="definition">Definition</h2>
        {concept.definition === null ? (
          <p className={styles.hint}>The stored definition cannot be read.</p>
        ) : (
          <pre className={styles.definition}>{concept.definition}</pre>
        )}
      </section>
      {concept.status === "invalid" && (
        <section className={styles.problem} aria-labelledby="repair">
          <h2 id="repair">This concept needs repair</h2>
          <p>
            Its definition no longer checks, so it has no values. Edit it to fix this.
          </p>
          {concept.issues.length > 0 && (
            <ul>
              {concept.issues.map((issue, index) => (
                <li key={index}>
                  {issue.concept ? `${issue.concept}: ` : ""}
                  {issue.message}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      {concept.states.length > 0 && (
        <section aria-labelledby="states" className={styles.section}>
          <h2 id="states">States</h2>
          <ul>
            {concept.states.map((state) => (
              <li key={state.key}>
                {state.label} <code>{state.key}</code>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
