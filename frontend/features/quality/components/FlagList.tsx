import Link from "next/link";
import { Panel, formatNumber, formatPercent } from "@/ui";
import { href } from "@/lib/api";
import type { FlagDefinition, Quality } from "../api";
import styles from "./Quality.module.css";

// "Data checks": each flag's title, how many people it raised of those it
// could check, the rule it applies, and a link to the people. `selection` is
// the URL query the links carry: cohort scope, wave and filters.
export function FlagList({
  definitions,
  quality,
  selection,
}: {
  definitions: readonly FlagDefinition[];
  quality: Quality;
  selection: URLSearchParams;
}) {
  return (
    <Panel title="Data checks">
      <div className={styles.body}>
        <p className={styles.caption}>
          {formatNumber(quality.size)} people in the selection. Counts are unweighted people:
          they describe records, not the population. A check compares only the waves where a
          person gave a value, so people with fewer than two values are not checked. Nothing
          is hidden or changed: recorded values stay as recorded.
        </p>
        <ul className={styles.flags}>
          {definitions.map((definition) => {
            const count = quality.flags.find((item) => item.key === definition.key);
            if (!count) throw new Error(`/quality has no count for ${definition.key}.`);
            return (
              <li key={definition.key} className={styles.flag}>
                <h3 className={styles.name}>{definition.title}</h3>
                <p className={styles.text}>{definition.description}</p>
                <p className={styles.count}>
                  {formatNumber(count.flagged)} of {formatNumber(count.checked)} people checked
                  {count.checked > 0
                    ? ` (${formatPercent(count.flagged / count.checked)})`
                    : ""}
                </p>
                <pre className={styles.rule}>
                  <code>{definition.rule}</code>
                </pre>
                <Link
                  href={href("/quality", selection, { flag: definition.key })}
                  prefetch={false}
                >
                  Show the people
                </Link>
              </li>
            );
          })}
        </ul>
      </div>
    </Panel>
  );
}
