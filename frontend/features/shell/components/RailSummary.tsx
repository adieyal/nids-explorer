import { formatNumber } from "@/ui/format";
import styles from "./Shell.module.css";

// The cohort rail's count line: how many people the page's selection holds in
// the viewed wave. Pages render it into the rail through ShellSidebar, because
// only the page's view knows the count.
export function RailSummary({
  wave,
  people,
  households,
}: {
  wave: number;
  people: number;
  households?: number;
}) {
  return (
    <p className={styles.summary}>
      <span className={styles.summaryCount}>{formatNumber(people)} people</span>
      <span className={styles.summaryMeta}>
        Wave {wave}
        {households !== undefined && ` · ${formatNumber(households)} households`}
      </span>
    </p>
  );
}
