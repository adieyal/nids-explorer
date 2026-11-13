"use client";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ConceptPicker, type FilterConcept } from "@/features/filters";
import { useNavigate } from "@/features/shell";
import { Button, SegmentedControl } from "@/ui";
import { BINNINGS, trajectoryHref, type Binning } from "../params";
import styles from "./TrajectoryControls.module.css";

const BINNING_LABELS: Record<Binning, string> = {
  fixed: "Fixed bands",
  baseline: "Baseline quintiles",
  wave: "Quintiles per wave",
};

// The concept followed (t=) and, for numbers, how its values are binned. A
// new concept or binning is a URL change rendered on the server; the old
// view stays visible, dimmed, meanwhile.
export function TrajectoryControls({
  concepts,
  concept,
  title,
  binning,
}: {
  // The curated concepts the picker lists before a search.
  concepts: FilterConcept[];
  concept: string;
  title: string;
  // The binning in use; null for a category.
  binning: Binning | null;
}) {
  const navigate = useNavigate(),
    search = useSearchParams(),
    [picking, setPicking] = useState(false),
    box = useRef<HTMLDivElement>(null),
    query = new URLSearchParams(search);

  useEffect(() => {
    if (!picking) return;
    const close = (event: KeyboardEvent | PointerEvent) => {
      if (
        (event instanceof KeyboardEvent && event.key === "Escape") ||
        (event instanceof PointerEvent && !box.current?.contains(event.target as Node))
      )
        setPicking(false);
    };
    document.addEventListener("keydown", close);
    document.addEventListener("pointerdown", close);
    return () => {
      document.removeEventListener("keydown", close);
      document.removeEventListener("pointerdown", close);
    };
  }, [picking]);

  return (
    <div className={styles.controls}>
      <div className={styles.concept} ref={box}>
        <span className={styles.label} id="trajectory-concept">
          Concept
        </span>
        <Button
          size="sm"
          aria-labelledby="trajectory-concept trajectory-concept-title"
          aria-expanded={picking}
          onClick={() => setPicking((open) => !open)}
        >
          <span id="trajectory-concept-title">{title}</span>
        </Button>
        {picking ? (
          <div className={styles.popover}>
            <ConceptPicker
              concepts={concepts}
              onPick={(key) => {
                setPicking(false);
                if (key !== concept)
                  navigate(trajectoryHref(query, { t: { concept: key, bins: null } }), {
                    scroll: false,
                  });
              }}
              onCancel={() => setPicking(false)}
            />
          </div>
        ) : null}
      </div>
      {binning ? (
        <SegmentedControl
          name="bins"
          label="Binning"
          value={binning}
          options={BINNINGS.map((mode) => ({
            value: mode,
            label: BINNING_LABELS[mode],
            href: trajectoryHref(query, { t: { concept, bins: mode } }),
          }))}
        />
      ) : null}
    </div>
  );
}
