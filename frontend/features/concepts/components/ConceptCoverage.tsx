import type { z } from "zod";
import { missingReasonSchema } from "@/lib/api";
import type { Concept, WaveCoverage } from "../api";
import { WAVES } from "../labels";
import styles from "./ConceptCoverage.module.css";

const REASON_LABELS: Record<z.infer<typeof missingReasonSchema>, string> = {
  not_collected: "not collected",
  no_record: "no record",
  missing_code: "missing code",
  out_of_range: "out of range",
  unmapped: "unmapped code",
};

const count = new Intl.NumberFormat("en");
const percent = new Intl.NumberFormat("en", {
  style: "percent",
  maximumFractionDigits: 1,
});

// Observed and missing counts per wave and, for a category concept, counts per
// state, over every person or household with a record in a wave's sources.
export function ConceptCoverage({
  concept,
  coverage,
}: {
  concept: Concept;
  coverage: WaveCoverage[];
}) {
  const byWave = new Map(coverage.map((entry) => [entry.wave, entry]));
  return (
    <section aria-labelledby="coverage" className={styles.section}>
      <h2 id="coverage">Coverage</h2>
      <p className={styles.hint}>
        Counts cover every {concept.entity} with a record in one of the
        wave&rsquo;s sources. Unweighted.
      </p>
      <table className={styles.table}>
        <thead>
          <tr>
            <th scope="col">Wave</th>
            <th scope="col">Observed</th>
            <th scope="col">Missing</th>
          </tr>
        </thead>
        <tbody>
          {WAVES.map((wave) => {
            const entry = byWave.get(wave);
            const missing = missingReasonSchema.options.flatMap((reason) => {
              const n = entry?.missing[reason];
              return n ? [`${count.format(n)} ${REASON_LABELS[reason]}`] : [];
            });
            return (
              <tr key={wave}>
                <th scope="row">{wave}</th>
                {entry ? (
                  <>
                    <td className={styles.number}>
                      {count.format(entry.observed)}
                    </td>
                    <td>
                      {missing.length === 0 ? "none" : missing.join(" · ")}
                    </td>
                  </>
                ) : (
                  <td colSpan={2} className={styles.absent}>
                    Not collected
                  </td>
                )}
              </tr>
            );
          })}
        </tbody>
      </table>
      {concept.kind === "category" && coverage.length > 0 && (
        <table className={styles.table}>
          <caption>Observed values by state</caption>
          <thead>
            <tr>
              <th scope="col">State</th>
              {coverage.map((entry) => (
                <th scope="col" key={entry.wave} className={styles.number}>
                  Wave {entry.wave}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {concept.states.map((state) => (
              <tr key={state.key}>
                <th scope="row">{state.label}</th>
                {coverage.map((entry) => {
                  const n = entry.states?.[state.key] ?? 0;
                  return (
                    <td key={entry.wave} className={styles.number}>
                      {count.format(n)}
                      {entry.observed > 0 && (
                        <span className={styles.share}>
                          {" "}
                          {percent.format(n / entry.observed)}
                        </span>
                      )}
                    </td>
                  );
                })}
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}
