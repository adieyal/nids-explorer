"use client";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { ConceptPicker, type FilterConcept } from "@/features/filters";
import { href } from "@/lib/api";
import { chartTexts, withCharts } from "../params";
import { ChartCard } from "./ChartCard";
import styles from "./Charts.module.css";

// The overview's charts, as the URL's `c=` parameters list them, over the
// displayed view's wave and canonical `filters`.
export function ChartGrid({
  concepts,
  wave,
  filters,
}: {
  concepts: FilterConcept[];
  wave: number;
  filters: readonly string[];
}) {
  const search = useSearchParams(),
    router = useRouter(),
    pathname = usePathname(),
    [adding, setAdding] = useState(false),
    texts = chartTexts(search),
    selection = new URLSearchParams({ wave: String(wave) });
  for (const text of filters) selection.append("f", text);
  const write = (next: readonly string[]) =>
    router.push(href(pathname, withCharts(search, next)), { scroll: false });
  return (
    <section className={styles.charts} aria-labelledby="charts-heading">
      <div className={styles.heading}>
        <h2 id="charts-heading">Charts</h2>
        <button
          type="button"
          className="secondary"
          onClick={() => setAdding(true)}
        >
          Add chart
        </button>
      </div>
      {adding && (
        <div className={styles.adding}>
          <ConceptPicker
            concepts={concepts}
            onPick={(key) => {
              setAdding(false);
              write([...texts, key]);
            }}
            onCancel={() => setAdding(false)}
          />
        </div>
      )}
      {!texts.length && (
        <p className={styles.note}>No charts. Add one to see how this selection is spread.</p>
      )}
      <div className={styles.grid}>
        {texts.map((text, index) => (
          <ChartCard
            // A chart's identity is its place and parameter: editing one
            // remounts only that card.
            key={`${index}:${text}`}
            text={text}
            concepts={concepts}
            selection={selection.toString()}
            onChange={(next) =>
              write(
                next === null
                  ? texts.filter((_, position) => position !== index)
                  : texts.map((value, position) => (position === index ? next : value)),
              )
            }
          />
        ))}
      </div>
    </section>
  );
}
