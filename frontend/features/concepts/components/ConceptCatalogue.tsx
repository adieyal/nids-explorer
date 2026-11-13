import Link from "next/link";
import { PageHeader } from "@/ui";
import { WaveRuler } from "@/ui/charts";
import type { Concept } from "../api";
import { ENTITY_LABELS, KIND_LABELS, WAVES } from "../labels";
import styles from "./ConceptCatalogue.module.css";

export function ConceptCatalogue({ concepts }: { concepts: Concept[] }) {
  return (
    <>
      <PageHeader
        title="Concepts"
        description="Curated, wave-harmonised definitions of survey variables: the sources each reads in every wave, how their codes map onto its states, and how many records each wave covers."
      />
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
                <td data-label="Kind">
                  <span>
                    {KIND_LABELS[concept.kind]}
                    {concept.unit && (
                      <span className={styles.unit}> · {concept.unit}</span>
                    )}
                  </span>
                </td>
                <td data-label="Entity">{ENTITY_LABELS[concept.entity]}</td>
                <td data-label="Waves">
                  <WaveRuler
                    present={
                      Object.fromEntries(
                        WAVES.map((wave) => [wave, concept.waves.includes(wave)]),
                      ) as Record<(typeof WAVES)[number], boolean>
                    }
                  />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  );
}
