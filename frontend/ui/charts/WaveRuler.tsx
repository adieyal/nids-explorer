import Link from "next/link";
import { WAVES, type Wave } from "../WaveSwitcher";
import styles from "./WaveRuler.module.css";

type Presence = boolean | "partial";

const STATE: Record<string, string> = {
  true: "present",
  false: "absent",
  partial: "partly present",
};

// The four waves as a constant row of marks: filled where present, hollow where
// absent, half-filled where partial. Each mark carries its wave number, and the
// row reads as text to assistive technology. With hrefFor each wave is a link,
// except where hrefFor gives undefined.
export function WaveRuler({
  present,
  size = "sm",
  hrefFor,
}: {
  present: Record<Wave, Presence>;
  size?: "sm" | "md";
  hrefFor?: (w: Wave) => string | undefined;
}) {
  const summary = WAVES.map((w) => `wave ${w} ${STATE[String(present[w])]}`).join(
    ", ",
  );
  return (
    <span
      className={`${styles.ruler} ${styles[size]}`}
      role={hrefFor ? undefined : "img"}
      aria-label={hrefFor ? undefined : `Waves: ${summary}`}
    >
      {WAVES.map((w) => {
        const state = String(present[w]),
          mark = (
            <>
              <span
                className={styles.mark}
                data-state={state}
                style={{ "--wave": `var(--wave-${w})` } as React.CSSProperties}
                aria-hidden="true"
              />
              <span className={styles.number} aria-hidden="true">
                {size === "md" ? `W${w}` : w}
              </span>
            </>
          );
        const href = hrefFor?.(w);
        return href !== undefined ? (
          <Link
            key={w}
            href={href}
            className={styles.wave}
            aria-label={`Wave ${w}: ${STATE[state]}`}
          >
            {mark}
          </Link>
        ) : (
          <span
            key={w}
            className={styles.wave}
            aria-label={hrefFor ? `Wave ${w}: ${STATE[state]}` : undefined}
          >
            {mark}
          </span>
        );
      })}
    </span>
  );
}
