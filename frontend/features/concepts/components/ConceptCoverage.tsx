import { useId } from "react";
import { MISSING_REASON_LABELS, missingReasonSchema } from "@/lib/api";
import { StackedBars, WaveRuler, type StackedState } from "@/ui/charts";
import { formatNumber } from "@/ui/format";
import type { Concept, WaveCoverage } from "../api";
import { WAVES } from "../labels";
import styles from "./ConceptCoverage.module.css";

// What coverage reads of a concept; a user concept has no sources.
type Covered = Pick<Concept, "kind" | "entity" | "states" | "waves">;

// A category concept's states with their categorical slots, in state order;
// past eight states the rest fold into the eighth, "Other".
function stackedStates(concept: Covered): {
  states: StackedState[];
  slotKey: (state: string) => string;
} {
  const folded = concept.states.length > 8,
    shown = folded ? concept.states.slice(0, 7) : concept.states,
    states: StackedState[] = shown.map((state, index) => ({
      key: state.key,
      label: state.label,
      slot: (index + 1) as StackedState["slot"],
    }));
  if (folded) states.push({ key: "other", label: "Other", slot: 8 });
  return {
    states,
    slotKey: (state) => (shown.some((known) => known.key === state) ? state : "other"),
  };
}

// The concept across the four waves: for a category, each wave's observed
// values as a 100 % stacked bar; then the observed and missing counts per
// wave, over every person or household with a record in a wave's sources.
export function ConceptCoverage({
  concept,
  coverage,
}: {
  concept: Covered;
  coverage: WaveCoverage[];
}) {
  const byWave = new Map(coverage.map((entry) => [entry.wave, entry])),
    // Unique per instance: the variable guide shows one per variable.
    headingId = useId(),
    present = Object.fromEntries(
      WAVES.map((wave) => [wave, concept.waves.includes(wave)]),
    ) as Record<(typeof WAVES)[number], boolean>;
  const stacked =
    concept.kind === "category" && concept.states.length > 0
      ? stackedStates(concept)
      : null;
  return (
    <section aria-labelledby={headingId} className={styles.section}>
      <h2 id={headingId} className={styles.title}>
        Across waves
      </h2>
      {stacked && (
        <StackedBars
          states={stacked.states}
          rows={WAVES.map((wave) => {
            const segments = new Map<string, { key: string; label: string; count: number }>();
            for (const [state, count] of Object.entries(byWave.get(wave)?.states ?? {})) {
              const key = stacked.slotKey(state),
                label = stacked.states.find((known) => known.key === key)?.label ?? state;
              segments.set(key, { key, label, count: (segments.get(key)?.count ?? 0) + count });
            }
            return { label: `W${wave}`, segments: [...segments.values()] };
          })}
        />
      )}
      <p className={styles.collected}>
        Collected in <WaveRuler present={present} size="md" />
      </p>
      <table className={styles.table}>
        <caption>
          Records per wave: every {concept.entity} with a record in one of the
          wave&rsquo;s sources. Unweighted.
        </caption>
        <thead>
          <tr>
            <th scope="col">Wave</th>
            <th scope="col" className={styles.number}>
              Observed
            </th>
            <th scope="col">Missing</th>
          </tr>
        </thead>
        <tbody>
          {WAVES.map((wave) => {
            const entry = byWave.get(wave);
            const missing = missingReasonSchema.options.flatMap((reason) => {
              const n = entry?.missing[reason];
              return n ? [`${formatNumber(n)} ${MISSING_REASON_LABELS[reason]}`] : [];
            });
            return (
              <tr key={wave}>
                <th scope="row" data-label="Wave">
                  W{wave}
                </th>
                {entry ? (
                  <>
                    <td className={styles.number} data-label="Observed">
                      {formatNumber(entry.observed)}
                    </td>
                    <td data-label="Missing">
                      {missing.length === 0 ? "None" : missing.join(" · ")}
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
    </section>
  );
}
