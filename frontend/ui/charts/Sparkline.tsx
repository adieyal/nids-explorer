import { formatNumber } from "../format";
import type { Wave } from "../WaveSwitcher";
import styles from "./Sparkline.module.css";

const PAD = 2;

// A word-sized line over the waves (value i is wave i + 1). A null stays a
// gap; a value with no neighbour is a dot. The values are also given as text.
export function Sparkline({
  values,
  width = 80,
  height = 20,
  highlight,
}: {
  values: (number | null)[];
  width?: number;
  height?: number;
  highlight?: Wave;
}) {
  const known = values.filter((v): v is number => v !== null),
    lo = Math.min(...known),
    hi = Math.max(...known),
    stepX = values.length > 1 ? (width - 2 * PAD) / (values.length - 1) : 0;
  const x = (i: number) => PAD + i * stepX,
    y = (v: number) =>
      hi === lo ? height / 2 : height - PAD - ((v - lo) / (hi - lo)) * (height - 2 * PAD);

  // Runs of consecutive known values; each run is one path.
  const runs: number[][] = [];
  values.forEach((v, i) => {
    if (v === null) return;
    const last = runs[runs.length - 1];
    if (last && last[last.length - 1] === i - 1) last.push(i);
    else runs.push([i]);
  });
  const text = values
    .map((v, i) => `W${i + 1} ${v === null ? "no value" : formatNumber(v)}`)
    .join(", ");
  const h = highlight !== undefined ? highlight - 1 : -1;

  return (
    <span className={styles.sparkline}>
      <svg
        width={width}
        height={height}
        viewBox={`0 0 ${width} ${height}`}
        aria-hidden="true"
        className={styles.svg}
      >
        {runs.map((run) =>
          run.length === 1 ? (
            <circle
              key={run[0]}
              cx={x(run[0])}
              cy={y(values[run[0]] as number)}
              r={1.75}
              className={styles.dot}
            />
          ) : (
            <path
              key={run[0]}
              d={run
                .map((i, k) => `${k ? "L" : "M"}${x(i).toFixed(2)} ${y(values[i] as number).toFixed(2)}`)
                .join(" ")}
              className={styles.line}
            />
          ),
        )}
        {h >= 0 && values[h] != null ? (
          <circle
            cx={x(h)}
            cy={y(values[h] as number)}
            r={2.5}
            className={styles.highlight}
          />
        ) : null}
      </svg>
      <span className={styles.srOnly}>{text}</span>
    </span>
  );
}
