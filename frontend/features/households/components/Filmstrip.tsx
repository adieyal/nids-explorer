import Link from "next/link";
import { href } from "@/lib/api";
import { FamilyDiagram } from "./FamilyDiagram";
import type { Frame } from "../api";
import styles from "./Filmstrip.module.css";

// The household's main line across the four waves: one family diagram per
// wave, the residents shared between neighbouring frames, and an empty frame
// where the main line stops. `wave` is the page's own household; `scope` is the
// URL's cohort scope, which the links carry.
export function Filmstrip({
  frames,
  wave,
  scope,
}: {
  frames: Frame[];
  wave: number;
  scope: URLSearchParams;
}) {
  // `shared` counts residents in common with the frame towards the anchor.
  const neighbour = (frame: number) => (frame < wave ? frame + 1 : frame - 1);
  return (
    <section className={styles.filmstrip} aria-labelledby="filmstrip-title">
      <div className={styles.intro}>
        <h2 id="filmstrip-title" className={styles.title}>
          The household across waves
        </h2>
        <p className={styles.note}>
          From this household, each step goes to the household in the next or previous wave
          that shares the most residents. Shared residents link snapshots; they don’t prove
          a lasting household or a common address.
        </p>
      </div>
      <ol className={styles.frames}>
        {frames.map((frame) => (
          <li
            key={frame.wave}
            className={styles.frame}
            data-current={frame.wave === wave ? "" : undefined}
            aria-current={frame.wave === wave ? "page" : undefined}
          >
            <div className={styles.head}>
              <span className={styles.wave}>W{frame.wave}</span>
              {frame.hhid === null ? (
                <span className={styles.muted}>Not reached</span>
              ) : frame.wave === wave ? (
                <strong>Household {frame.hhid}</strong>
              ) : (
                <Link href={href(`/households/${frame.wave}/${frame.hhid}`, scope)}>
                  Household {frame.hhid}
                </Link>
              )}
              {frame.hhid !== null && frame.shared !== null ? (
                <span className={styles.shared}>
                  {frame.shared} {frame.shared === 1 ? "resident" : "residents"} shared with W
                  {neighbour(frame.wave)}
                </span>
              ) : null}
            </div>
            {frame.hhid === null ? (
              <p className={styles.empty}>
                No household in wave {frame.wave} shares residents with this line.
              </p>
            ) : (
              <FamilyDiagram
                layout={frame.layout}
                family={frame.family}
                urls={Object.fromEntries(
                  frame.family.nodes
                    .filter((node) => node.indexed)
                    .map((node) => [String(node.pid), href(`/people/${node.pid}`, scope, { wave: frame.wave })]),
                )}
              />
            )}
          </li>
        ))}
      </ol>
    </section>
  );
}
