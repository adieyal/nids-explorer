import type { Concept } from "@/features/concepts";
import { MISSING_REASON_LABELS } from "@/lib/api";
import { Disclosure, formatMoney } from "@/ui";
import { formatConceptNumber } from "@/ui/format";
import type { RaisedFlag } from "../api";
import styles from "./Quality.module.css";

type Described = Pick<Concept, "title" | "kind" | "unit" | "states">;

// The reading in one of the flag's waves. A flag compares values only, so a
// cell that is not one is an API error.
function reading(flag: RaisedFlag, concept: Described, wave: number): string {
  const cell = flag.cells[wave - 1];
  if (typeof cell === "string") {
    const state = concept.states.find((item) => item.key === cell);
    if (!state) throw new Error(`${flag.concept} has no state ${cell}.`);
    return state.label;
  }
  if (typeof cell === "number") {
    if (concept.kind === "category")
      throw new Error(`${flag.concept} is a category but ${flag.key} holds a number.`);
    return concept.kind === "money" ? formatMoney(cell) : formatConceptNumber(cell, concept.unit);
  }
  throw new Error(
    `${flag.key} flags wave ${wave}, but its reading there is ${
      cell === null ? "empty" : MISSING_REASON_LABELS[cell.missing]
    }.`,
  );
}

// The waves in the flag's offending pairs, in order, with equal consecutive
// readings joined: "Grade 1 (W1) → No schooling (W2, W3, W4)".
function readings(flag: RaisedFlag, concept: Described): string {
  const waves = [...new Set(flag.pairs.flat())].sort((a, b) => a - b),
    groups: { text: string; waves: number[] }[] = [];
  for (const wave of waves) {
    const text = reading(flag, concept, wave),
      last = groups.at(-1);
    if (last?.text === text) last.waves.push(wave);
    else groups.push({ text, waves: [wave] });
  }
  return groups
    .map(({ text, waves: group }) => `${text} (${group.map((wave) => `W${wave}`).join(", ")})`)
    .join(" → ");
}

// The person timeline's strip: one item per raised flag, its readings, and the
// rule it applies. `describe` returns the concept a flag reads, as the
// timeline's rows do. A flag never changes a value.
export function PersonFlags({
  flags,
  describe,
}: {
  flags: readonly RaisedFlag[];
  describe: (concept: string) => Described;
}) {
  if (flags.length === 0) return null;
  return (
    <ul className={styles.strip} aria-label="Data checks raised for this person">
      {flags.map((flag) => (
        <li key={flag.key} className={styles.item}>
          <p>
            <strong>{flag.title}</strong>: {readings(flag, describe(flag.concept))}
          </p>
          <div className={styles.itemRule}>
            <Disclosure summary="What this checks">
              <pre className={styles.rule}>
                <code>{flag.rule}</code>
              </pre>
            </Disclosure>
          </div>
        </li>
      ))}
    </ul>
  );
}
