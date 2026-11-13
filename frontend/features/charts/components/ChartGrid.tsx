"use client";
import { usePathname, useSearchParams } from "next/navigation";
import { use, useState } from "react";
import { ConceptPicker, type FilterConcept } from "@/features/filters";
import { href } from "@/lib/api";
import type { ChartResult } from "../api";
import { chartTexts, withCharts } from "../params";
import { ChartCard } from "./ChartCard";
import styles from "./Charts.module.css";

// The overview's charts, as the URL's `c=` parameters list them, over the
// displayed view's wave and canonical `filters`. `charts` resolves to the
// server's charts for this render, keyed by `c=` text; render the grid in a
// Suspense boundary.
export function ChartGrid({
  concepts,
  wave,
  filters,
  charts,
}: {
  concepts: FilterConcept[];
  wave: number;
  filters: readonly string[];
  charts: Promise<Record<string, ChartResult>>;
}) {
  const search = useSearchParams(),
    pathname = usePathname(),
    initial = use(charts),
    [adding, setAdding] = useState(false),
    texts = chartTexts(search),
    selection = new URLSearchParams({ wave: String(wave) });
  for (const text of filters) selection.append("f", text);
  // Adding, splitting or removing a chart changes only the URL (no server
  // render); the edited card fetches its own chart.
  const write = (next: readonly string[]) =>
    window.history.pushState(
      null,
      "",
      href(pathname, withCharts(search, next)),
    );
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
            initial={initial[text]}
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
