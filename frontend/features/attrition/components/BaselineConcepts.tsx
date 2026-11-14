"use client";
import { useSearchParams } from "next/navigation";
import { useEffect, useRef, useState } from "react";
import { ConceptPicker, type FilterConcept } from "@/features/filters";
import { useNavigate } from "@/features/shell";
import { Button, Chip } from "@/ui";
import { attritionHref } from "../params";
import styles from "./BaselineConcepts.module.css";

// The API takes at most this many concepts (docs/design/phase7.md §3.2).
const MAX_CONCEPTS = 12;

// The concepts the page compares at baseline (a=): chips to remove one and a
// picker to add one. `chosen` are the concepts in use, whether the URL named
// them or the API chose them; the first change writes them all to the URL.
export function BaselineConcepts({
  chosen,
  concepts,
}: {
  chosen: { key: string; title: string }[];
  // The curated concepts the picker lists before a search.
  concepts: FilterConcept[];
}) {
  const navigate = useNavigate(),
    search = useSearchParams(),
    [picking, setPicking] = useState(false),
    box = useRef<HTMLDivElement>(null),
    keys = chosen.map((concept) => concept.key),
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
    <div className={styles.concepts} ref={box}>
      <span className={styles.label} id="attrition-concepts">
        Compared at baseline
      </span>
      <ul className={styles.list} aria-labelledby="attrition-concepts">
        {chosen.map(({ key, title }) => (
          <li key={key}>
            <Chip
              label={title}
              removeHref={
                // The API has no empty list: the last concept stays.
                keys.length > 1
                  ? attritionHref(query, { a: keys.filter((other) => other !== key) })
                  : undefined
              }
            />
          </li>
        ))}
      </ul>
      {keys.length < MAX_CONCEPTS ? (
        <Button
          size="sm"
          aria-expanded={picking}
          aria-describedby="attrition-concepts"
          onClick={() => setPicking((open) => !open)}
        >
          Add concept
        </Button>
      ) : null}
      {picking ? (
        <div className={styles.popover}>
          <ConceptPicker
            concepts={concepts}
            accepts={(concept) => !keys.includes(concept.key)}
            onPick={(key) => {
              setPicking(false);
              navigate(attritionHref(query, { a: [...keys, key] }), { scroll: false });
            }}
            onCancel={() => setPicking(false)}
          />
        </div>
      ) : null}
    </div>
  );
}
