import Link from "next/link";
import { formatNumber } from "@/ui";
import { href } from "@/lib/api";
import type { FlagDefinition, Quality } from "../api";
import styles from "./Quality.module.css";

// One line for the overview: the people each data check flagged in the
// selection, linking to the checks. The API sends counts per check and no
// count of distinct people, so the checks are not added together.
// `selection` is the URL query the link carries: cohort scope, wave and filters.
export function QualitySummary({
  definitions,
  quality,
  selection,
}: {
  definitions: readonly FlagDefinition[];
  quality: Quality;
  selection: URLSearchParams;
}) {
  const parts = definitions.map((definition) => {
    const count = quality.flags.find((item) => item.key === definition.key);
    if (!count) throw new Error(`/quality has no count for ${definition.key}.`);
    return `${definition.title}: ${formatNumber(count.flagged)}`;
  });
  return (
    <p className={styles.summary}>
      Data checks, people flagged: {parts.join(" · ")} ·{" "}
      <Link href={href("/quality", selection)} prefetch={false}>
        Review the checks
      </Link>
    </p>
  );
}
