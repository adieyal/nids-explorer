"use client";
import Link from "next/link";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useId, useMemo, useState } from "react";
import { href, type Issue, type Predicate } from "@/lib/api";
import { filterLabel, type FilterConcept } from "../labels";
import {
  canonicalQuery,
  filterTexts,
  hasLegacyFilters,
  withFilters,
  withoutFilters,
} from "../params";
import { FilterSyntaxError, parseFilter, type Filter } from "../syntax";
import { ConceptPicker } from "./ConceptPicker";
import { FilterEditor } from "./FilterEditor";
import styles from "./Filters.module.css";

type Chip =
  | { text: string; filter: Filter; error?: undefined }
  | { text: string; filter?: undefined; error: string };

function chipFor(text: string): Chip {
  try {
    return { text, filter: parseFilter(text) };
  } catch (error) {
    if (!(error instanceof FilterSyntaxError)) throw error;
    return { text, error: error.message };
  }
}

// The filter being edited: its position in the URL's list and its concept. A
// new filter sits one past the end until its first complete edit lands there
// (`isNew`). An editor opened by "Add filter" stays below the list (`below`) so
// it is not remounted, and focus kept, when its filter first appears.
type Editing = {
  index: number;
  concept: string;
  isNew: boolean;
  below: boolean;
};

const sameTexts = (a: readonly string[], b: readonly string[]) =>
  a.length === b.length && a.every((text, index) => text === b[index]);

// The overview's filters as chips: they read and write the URL's `f=`
// parameters. `predicate` is what the backend applied for the displayed
// results and `current` says whether those results answer the current URL;
// `issues` are the backend's objections to the current URL's filters.
export function FilterChips({
  concepts,
  predicate,
  current,
  issues,
}: {
  concepts: FilterConcept[];
  predicate: Predicate | undefined;
  current: boolean;
  issues: Issue[];
}) {
  const router = useRouter(),
    pathname = usePathname(),
    search = useSearchParams(),
    id = useId(),
    [editing, setEditing] = useState<Editing | null>(null),
    [picking, setPicking] = useState(false),
    byKey = useMemo(
      () => new Map(concepts.map((concept) => [concept.key, concept])),
      [concepts],
    ),
    texts = filterTexts(search),
    chips = texts.map(chipFor),
    legacy = hasLegacyFilters(search),
    applied = current ? predicate?.filters : undefined,
    warnings = current ? (predicate?.warnings ?? []) : [];

  // The backend answers with the canonical form of what it applied, including
  // translated legacy parameters; the URL then says the same, in place.
  useEffect(() => {
    if (!applied) return;
    if (!hasLegacyFilters(search) && sameTexts(filterTexts(search), applied))
      return;
    router.replace(href(pathname, canonicalQuery(search, applied)), {
      scroll: false,
    });
  }, [applied, search, pathname, router]);

  // Close the editor when its filter has gone (Back, Forward, removal), and
  // treat a new filter as existing once its first edit is in the URL.
  const conceptAt = (index: number) => chips[index]?.filter?.concept;
  if (editing && conceptAt(editing.index) !== editing.concept) {
    if (!editing.isNew) setEditing(null);
  } else if (editing?.isNew) setEditing({ ...editing, isNew: false });

  const chipId = (index: number) => `${id}-chip-${index}`;
  function commit(next: readonly string[]) {
    router.push(href(pathname, withFilters(search, next)), { scroll: false });
  }
  function remove(index: number) {
    if (editing?.index === index) setEditing(null);
    else if (editing && editing.index > index)
      setEditing({ ...editing, index: editing.index - 1 });
    commit(texts.filter((_, position) => position !== index));
    document.getElementById(`${id}-add`)?.focus();
  }
  function finishEditing() {
    const index = editing?.index;
    setEditing(null);
    const chip = index === undefined ? null : document.getElementById(chipId(index));
    (chip ?? document.getElementById(`${id}-add`))?.focus();
  }

  const shown = new Set(chips.flatMap((chip) => chip.filter?.concept ?? [])),
    unplaced = [...issues, ...warnings].filter(
      (issue) => issue.concept === null || !shown.has(issue.concept),
    );
  const editor = (index: number, key: string, chip: Chip | undefined) => {
    const concept = byKey.get(key);
    return (
      concept && (
        <FilterEditor
          concept={concept}
          text={chip?.text}
          filter={chip?.filter ?? null}
          onCommit={(text) => {
            const next = [...texts],
              at = Math.min(index, texts.length);
            next[at] = text;
            commit(next);
          }}
          onDone={finishEditing}
        />
      )
    );
  };

  return (
    <div className={styles.panel}>
      {unplaced.length > 0 && (
        <ul className={styles.problems} role="alert">
          {unplaced.map((issue, index) => (
            <li key={index}>
              {issue.concept && <strong>{issue.concept}: </strong>}
              {issue.message}
            </li>
          ))}
        </ul>
      )}
      {chips.length > 0 && (
        <ul className={styles.chips} aria-label="Filters">
          {chips.map((chip, index) => {
            const concept = chip.filter && byKey.get(chip.filter.concept),
              label = chip.filter
                ? filterLabel(chip.filter, concept)
                : chip.text,
              notes = chip.filter
                ? [...issues, ...warnings].filter(
                    (issue) => issue.concept === chip.filter.concept,
                  )
                : [],
              open = editing?.index === index && !editing.below;
            return (
              <li
                key={index}
                className={styles.chip}
                data-problem={chip.error !== undefined || notes.length > 0}
              >
                <div className={styles.chipRow}>
                  {concept ? (
                    <button
                      type="button"
                      id={chipId(index)}
                      className={styles.chipLabel}
                      aria-expanded={open}
                      onClick={() => {
                        setPicking(false);
                        setEditing(
                          open
                            ? null
                            : {
                                index,
                                concept: concept.key,
                                isNew: false,
                                below: false,
                              },
                        );
                      }}
                    >
                      {label}
                    </button>
                  ) : (
                    <span id={chipId(index)} className={styles.chipLabel}>
                      {label}
                    </span>
                  )}
                  <button
                    type="button"
                    className={styles.remove}
                    aria-label={`Remove filter: ${label}`}
                    onClick={() => remove(index)}
                  >
                    ×
                  </button>
                </div>
                {chip.error && <p className={styles.problem}>{chip.error}</p>}
                {chip.filter && !concept && (
                  <p className={styles.problem}>
                    The catalogue has no concept called “{chip.filter.concept}”.
                  </p>
                )}
                {notes.map((note, position) => (
                  <p
                    key={position}
                    className={
                      issues.includes(note) ? styles.problem : styles.warning
                    }
                  >
                    {note.message}
                  </p>
                ))}
                {open && editor(index, editing.concept, chip)}
              </li>
            );
          })}
        </ul>
      )}
      {editing?.below && (
        <div className={styles.chip}>
          {editor(editing.index, editing.concept, chips[editing.index])}
        </div>
      )}
      {picking ? (
        <ConceptPicker
          concepts={concepts}
          onPick={(key) => {
            setPicking(false);
            setEditing({
              index: texts.length,
              concept: key,
              isNew: true,
              below: true,
            });
          }}
          onCancel={() => {
            setPicking(false);
            document.getElementById(`${id}-add`)?.focus();
          }}
        />
      ) : (
        <button
          type="button"
          id={`${id}-add`}
          className={styles.add}
          onClick={() => {
            setEditing(null);
            setPicking(true);
          }}
        >
          Add filter
        </button>
      )}
      {(chips.length > 0 || legacy) && (
        <Link
          prefetch={false}
          className={styles.clear}
          href={href(pathname, withoutFilters(search))}
          onClick={() => setEditing(null)}
        >
          Clear filters
        </Link>
      )}
    </div>
  );
}
