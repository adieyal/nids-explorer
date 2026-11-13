"use client";
import { useState } from "react";
import type { FilterConcept } from "../labels";
import styles from "./Filters.module.css";

const GROUPS = [
  ["person", "Person"],
  ["household", "Household"],
] as const;

// Chooses the concept for a new filter: searchable, grouped by entity.
export function ConceptPicker({
  concepts,
  onPick,
  onCancel,
}: {
  concepts: FilterConcept[];
  onPick: (key: string) => void;
  onCancel: () => void;
}) {
  const [query, setQuery] = useState(""),
    words = query.trim().toLowerCase(),
    matches = concepts
      .filter(
        (concept) =>
          !words ||
          concept.title.toLowerCase().includes(words) ||
          concept.key.includes(words),
      )
      .sort((a, b) => a.title.localeCompare(b.title));
  return (
    <div className={styles.picker}>
      <input
        type="search"
        // The picker opens on request, so its search takes focus.
        autoFocus
        aria-label="Search concepts"
        placeholder="Search concepts"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
      {!concepts.length && (
        <p className={styles.hint}>The concept catalogue lists no concepts.</p>
      )}
      {concepts.length > 0 && !matches.length && (
        <p className={styles.hint}>No concept matches “{query.trim()}”.</p>
      )}
      {GROUPS.map(([entity, label]) => {
        const group = matches.filter((concept) => concept.entity === entity);
        return (
          group.length > 0 && (
            <section key={entity} aria-label={label}>
              <h3>{label}</h3>
              <ul>
                {group.map((concept) => (
                  <li key={concept.key}>
                    <button type="button" onClick={() => onPick(concept.key)}>
                      {concept.title}
                      <small>{concept.kind}</small>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          )
        );
      })}
      <button type="button" className={styles.done} onClick={onCancel}>
        Cancel
      </button>
    </div>
  );
}
