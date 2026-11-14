import Link from "next/link";
import type { ReactNode } from "react";
import { href } from "@/lib/api";
import { PageHeader } from "@/ui";
import { WaveRuler } from "@/ui/charts";
import type { Concept } from "../api";
import { ENTITY_LABELS, KIND_LABELS, WAVES } from "../labels";
import styles from "./ConceptCatalogue.module.css";

// `scope` is the URL's cohort scope, carried by the concept links; `children`
// (the user's own concepts) come between the header and the curated table.
export function ConceptCatalogue({
  concepts,
  scope,
  children,
}: {
  concepts: Concept[];
  scope: URLSearchParams;
  children?: ReactNode;
}) {
  return (
    <>
      <PageHeader
        title="Concepts"
        description="Curated, wave-harmonised definitions of survey variables: the sources each reads in every wave, how their codes map onto its states, and how many records each wave covers."
      />
      {children}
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
                    href={href(`/concepts/${encodeURIComponent(concept.key)}`, scope)}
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
