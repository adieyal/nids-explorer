import Link from "next/link";
import type { Concept } from "../api";
import { ENTITY_LABELS, KIND_LABELS, WAVES } from "../labels";
import styles from "./ConceptCatalogue.module.css";

export function ConceptCatalogue({ concepts }: { concepts: Concept[] }) {
  return (
    <>
      <header className={styles.heading}>
        <h1>Concept catalogue</h1>
        <p>
          Curated, wave-harmonised definitions of survey variables. Each concept
          lists the sources it reads in every wave, how their codes map onto its
          states, and how many records each wave covers.
        </p>
      </header>
      {concepts.length === 0 ? (
        <p role="status">The catalogue holds no curated concepts.</p>
      ) : (
        <table className={styles.table}>
          <caption>{concepts.length} curated concepts</caption>
          <thead>
            <tr>
              <th scope="col">Concept</th>
              <th scope="col">Kind</th>
              <th scope="col">Entity</th>
              <th scope="col">Waves</th>
            </tr>
          </thead>
          <tbody>
            {concepts.map((concept) => (
              <tr key={concept.key}>
                <th scope="row">
                  <Link
                    prefetch={false}
                    href={`/concepts/${encodeURIComponent(concept.key)}`}
                  >
                    {concept.title}
                  </Link>
                  <code className={styles.key}>{concept.key}</code>
                </th>
                <td>
                  {KIND_LABELS[concept.kind]}
                  {concept.unit && (
                    <span className={styles.unit}> · {concept.unit}</span>
                  )}
                </td>
                <td>{ENTITY_LABELS[concept.entity]}</td>
                <td>
                  <span
                    className={styles.waves}
                    aria-label={`Collected in wave ${concept.waves.join(", ")}`}
                  >
                    {WAVES.map((wave) => (
                      <span
                        key={wave}
                        aria-hidden="true"
                        className={
                          concept.waves.includes(wave)
                            ? styles.collected
                            : styles.absent
                        }
                      >
                        {wave}
                      </span>
                    ))}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
