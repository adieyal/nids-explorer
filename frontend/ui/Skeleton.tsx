import styles from "./Skeleton.module.css";

const DEFAULT_HEIGHT = { text: undefined, block: 96, chart: 220, table: undefined };

// A placeholder shaped like the content that is loading, for Suspense
// fallbacks. It is decorative: the region that loads carries aria-busy.
export function Skeleton({
  shape,
  lines = shape === "table" ? 5 : 3,
  height,
}: {
  shape: "text" | "block" | "chart" | "table";
  lines?: number;
  height?: number;
}) {
  if (shape === "text" || shape === "table")
    return (
      <div className={`${styles.stack} ${styles[shape]}`} aria-hidden="true">
        {Array.from({ length: lines }, (_, index) => (
          <span key={index} className={styles.line} />
        ))}
      </div>
    );
  if (shape === "chart")
    return (
      <div
        className={styles.chart}
        style={{ height: height ?? DEFAULT_HEIGHT.chart }}
        aria-hidden="true"
      >
        <span className={`${styles.line} ${styles.title}`} />
        {Array.from({ length: lines + 2 }, (_, index) => (
          <span key={index} className={styles.bar} />
        ))}
      </div>
    );
  return (
    <div
      className={styles.block}
      style={{ height: height ?? DEFAULT_HEIGHT.block }}
      aria-hidden="true"
    />
  );
}
