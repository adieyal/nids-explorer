import { swatchVar, type Swatch } from "./palette";
import styles from "./Legend.module.css";

// "no_evidence" is a hollow neutral mark: no record of the person in a wave.
export type LegendItem = { label: string; slot: Swatch | "no_evidence" };

// Names every series beside its swatch, so identity is never colour alone.
export function Legend({ items }: { items: LegendItem[] }) {
  return (
    <ul className={styles.legend}>
      {items.map((item) => (
        <li key={`${item.slot}-${item.label}`} className={styles.item}>
          <span
            className={styles.swatch}
            data-swatch={typeof item.slot === "number" ? "slot" : item.slot}
            style={
              typeof item.slot === "number"
                ? { background: swatchVar(item.slot) }
                : undefined
            }
            aria-hidden="true"
          />
          {item.label}
        </li>
      ))}
    </ul>
  );
}
