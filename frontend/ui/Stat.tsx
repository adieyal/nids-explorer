import type { ReactNode } from "react";
import { formatMoney, formatNumber, formatPercent } from "./format";
import styles from "./Stat.module.css";

const FORMATS = {
  number: (value: number) => formatNumber(value),
  money: (value: number) => formatMoney(value),
  // value is a share in 0..1
  percent: (value: number) => formatPercent(value),
};

// One labelled figure. The value is a raw number; formatting happens here so
// every page shows numbers the same way.
export function Stat({
  label,
  value,
  format,
  note,
}: {
  label: ReactNode;
  value: number;
  format: "number" | "money" | "percent";
  note?: ReactNode;
}) {
  return (
    <div className={styles.stat}>
      <span className={styles.label}>{label}</span>
      <span className={styles.value}>{FORMATS[format](value)}</span>
      {note ? <span className={styles.note}>{note}</span> : null}
    </div>
  );
}

// Two to four Stats inline, separated by rules; wraps on narrow screens.
export function StatRow({ children }: { children: ReactNode }) {
  return <div className={styles.row}>{children}</div>;
}
