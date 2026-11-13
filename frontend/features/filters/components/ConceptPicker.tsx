"use client";
import { useEffect, useState } from "react";
import { searchConcepts, type ConceptSummary } from "@/features/concepts";
import type { FilterConcept } from "../labels";
import styles from "./Filters.module.css";

const GROUPS = [
  ["person", "Person"],
  ["household", "Household"],
] as const;

// Typing pauses this long before the search request goes out.
const SEARCH_DELAY = 250;
const SEARCH_LIMIT = 40;

// What the picker knows about the chosen concept.
export type PickedConcept = Pick<
  ConceptSummary,
  "key" | "title" | "entity" | "kind" | "provenance"
>;

type Results = { text: string; found: PickedConcept[] };

// Chooses a concept: lists `concepts` (the curated ones) until a search is
// typed, then searches every concept, curated first; automatic concepts are
// marked as not harmonised. Grouped by entity. `accepts`, when given, limits
// both the list and the search results to the concepts it accepts.
export function ConceptPicker({
  concepts,
  accepts = () => true,
  onPick,
  onCancel,
}: {
  concepts: FilterConcept[];
  accepts?: (concept: PickedConcept) => boolean;
  onPick: (key: string, concept: PickedConcept) => void;
  onCancel: () => void;
}) {
  const [query, setQuery] = useState(""),
    [results, setResults] = useState<Results | null>(null),
    [error, setError] = useState(""),
    words = query.trim();

  useEffect(() => {
    if (!words) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      searchConcepts(words, SEARCH_LIMIT, controller.signal)
        .then((found) => {
          setError("");
          setResults({ text: words, found });
        })
        .catch((reason: unknown) => {
          if (controller.signal.aborted) return;
          setError(
            reason instanceof Error ? reason.message : "The search failed.",
          );
        });
    }, SEARCH_DELAY);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [words]);

  const browsing = !words,
    searching = !browsing && results?.text !== words && !error,
    matches: PickedConcept[] = (
      browsing
        ? concepts
            .map((concept) => ({ ...concept, provenance: "curated" as const }))
            .sort((a, b) => a.title.localeCompare(b.title))
        : (results?.found ?? [])
    ).filter(accepts);
  return (
    <div className={styles.picker}>
      <input
        type="search"
        // The picker opens on request, so its search takes focus.
        autoFocus
        aria-label="Search concepts"
        placeholder="Search all concepts"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
      />
      {browsing && !concepts.length && (
        <p className={styles.hint}>The concept catalogue lists no concepts.</p>
      )}
      {searching && (
        <p className={styles.hint} role="status">
          Searching…
        </p>
      )}
      {error && !browsing && (
        <p className={styles.problem} role="alert">
          {error}
        </p>
      )}
      {!browsing && !searching && !error && !matches.length && (
        <p className={styles.hint}>No concept matches “{words}”.</p>
      )}
      {!browsing && !searching && results?.found.length === SEARCH_LIMIT && (
        <p className={styles.hint}>
          Showing the first {SEARCH_LIMIT} matches; type more to narrow them.
        </p>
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
                    <button
                      type="button"
                      onClick={() => onPick(concept.key, concept)}
                    >
                      <span>
                        {concept.title}
                        {concept.provenance === "automatic" && (
                          <span className={styles.automatic}>
                            <code>{concept.key}</code>
                            <span className={styles.badge}>not harmonised</span>
                          </span>
                        )}
                      </span>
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
