"use client";
import Link from "next/link";
import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, useId, useMemo, useState } from "react";
import { conceptEntry } from "@/features/concepts";
import { useNavigate } from "@/features/shell";
import { href, type Issue, type Predicate } from "@/lib/api";
import { readScope } from "@/lib/scope";
import { Chip } from "@/ui";
import { conditionsOf, formatLiterals, literalsOf, type Literal } from "../compound";
import {
  expressionLabel,
  filterLabel,
  toFilterConcept,
  type FilterConcept,
} from "../labels";
import {
  ADD_FILTER,
  canonicalQuery,
  filterTexts,
  hasLegacyFilters,
  withFilters,
  withoutAdd,
  withoutFilters,
} from "../params";
import {
  FilterSyntaxError,
  formatFilter,
  parseExpression,
  parseFilter,
  type Predicate as Expression,
} from "@/features/language";
import { ChipEditor } from "./ChipEditor";
import { ConceptPicker } from "./ConceptPicker";
import { FilterEditor } from "./FilterEditor";
import styles from "./Filters.module.css";

// One `f=` value: its expression, the OR of literals the chip controls edit
// (null for any other shape), and the concepts it names; or why it does not
// parse.
type Chip =
  | {
      text: string;
      expression: Expression;
      literals: Literal[] | null;
      concepts: string[];
      error?: undefined;
    }
  | {
      text: string;
      expression?: undefined;
      literals: null;
      concepts: string[];
      error: string;
    };

function chipFor(text: string): Chip {
  try {
    const expression = parseExpression(text);
    return {
      text,
      expression,
      literals: literalsOf(expression),
      concepts: [
        ...new Set(conditionsOf(expression).map((condition) => condition.concept)),
      ],
    };
  } catch (error) {
    if (!(error instanceof FilterSyntaxError)) throw error;
    return { text, literals: null, concepts: [], error: error.message };
  }
}

// The chip being edited: its position in the URL's list, and the alternative
// (`literal`) whose condition editor is open with its concept, or null for
// none. A new filter sits one past the end of the list, and a new alternative
// one past the end of its chip, until the first complete edit lands there
// (`isNew`). An editor opened by "Add filter" stays below the list (`below`) so
// it is not remounted, and focus kept, when its filter first appears.
type Editing = {
  index: number;
  literal: number | null;
  concept: string | null;
  isNew: boolean;
  below: boolean;
};

// A concept outside the curated list, fetched by key: its definition, or why
// it could not be read.
type Fetched = FilterConcept | { error: string };

const sameTexts = (a: readonly string[], b: readonly string[]) =>
  a.length === b.length && a.every((text, index) => text === b[index]);

// The overview's filters as chips: they read and write the URL's `f=`
// parameters, and `add=<concept>` opens a new filter's editor. Concepts not in
// the curated `concepts` are fetched by key. `predicate` is what the backend applied for the displayed
// results and `current` says whether those results answer the current URL;
// `issues` are the backend's objections to the current URL's filters.
export function FilterChips({
  concepts,
  predicate,
  current,
  issues,
  wave,
}: {
  concepts: FilterConcept[];
  predicate: Predicate | undefined;
  current: boolean;
  issues: Issue[];
  // The viewed wave, which "Edit as text" checks a chip's rule in.
  wave: number;
}) {
  const navigate = useNavigate(),
    pathname = usePathname(),
    search = useSearchParams(),
    id = useId(),
    [editing, setEditing] = useState<Editing | null>(null),
    [picking, setPicking] = useState(false),
    [fetched, setFetched] = useState<Record<string, Fetched>>({}),
    byKey = useMemo(
      () => new Map(concepts.map((concept) => [concept.key, concept])),
      [concepts],
    ),
    lookup = (key: string): FilterConcept | undefined => {
      const found = byKey.get(key) ?? fetched[key];
      return found && "key" in found ? found : undefined;
    },
    texts = filterTexts(search),
    chips = texts.map(chipFor),
    legacy = hasLegacyFilters(search),
    applied = current ? predicate?.filters : undefined,
    warnings = current ? (predicate?.warnings ?? []) : [];

  // The backend answers with the canonical form of what it applied, including
  // translated legacy parameters; the URL then says the same, in place. The
  // selection is unchanged, so the server need not render again.
  useEffect(() => {
    if (!applied) return;
    if (!hasLegacyFilters(search) && sameTexts(filterTexts(search), applied))
      return;
    window.history.replaceState(
      null,
      "",
      href(pathname, canonicalQuery(search, applied)),
    );
  }, [applied, search, pathname]);

  // A concept from outside the curated list is fetched once it is needed.
  const wanted = [
    ...chips.flatMap((chip) => chip.concepts),
    ...(editing?.concept ? [editing.concept] : []),
  ]
    .filter((key) => !byKey.has(key) && !(key in fetched))
    .join("\n");
  useEffect(() => {
    for (const key of wanted ? wanted.split("\n") : [])
      conceptEntry(key).then(
        (entry) =>
          setFetched((known) => ({ ...known, [key]: toFilterConcept(entry) })),
        (error: unknown) =>
          setFetched((known) => ({
            ...known,
            [key]: {
              error:
                error instanceof Error
                  ? error.message
                  : `Could not read the concept ${key}.`,
            },
          })),
      );
  }, [wanted]);

  // `add=<concept>` (from the variable guide) opens a new filter for that
  // concept, then leaves the URL.
  const adding = search.get(ADD_FILTER);
  useEffect(() => {
    if (!adding) return;
    setPicking(false);
    setEditing({
      index: filterTexts(search).length,
      literal: 0,
      concept: adding,
      isNew: true,
      below: true,
    });
    window.history.replaceState(null, "", href(pathname, withoutAdd(search)));
  }, [adding, search, pathname]);

  // Close the editor when its chip or alternative has gone (Back, Forward,
  // removal), and treat a new one as existing once its first edit is in the
  // URL.
  const conceptAt = (index: number, literal: number) =>
    chips[index]?.literals?.[literal]?.condition.concept;
  if (editing && editing.literal === null) {
    if (!chips[editing.index]) setEditing(null);
  } else if (editing && conceptAt(editing.index, editing.literal!) !== editing.concept) {
    if (!editing.isNew)
      setEditing(
        editing.below || !chips[editing.index]
          ? null
          : { ...editing, literal: null, concept: null },
      );
  } else if (editing?.isNew) setEditing({ ...editing, isNew: false });

  const chipId = (index: number) => `${id}-chip-${index}`;
  function commit(next: readonly string[]) {
    navigate(href(pathname, withFilters(search, next)), { scroll: false });
  }
  // Writes chip `index` (one past the end: a new chip) as `replacement`, any
  // number of `f=` values.
  function commitChip(index: number, replacement: readonly string[]) {
    commit([...texts.slice(0, index), ...replacement, ...texts.slice(index + 1)]);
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

  const shown = new Set(chips.flatMap((chip) => chip.concepts)),
    unplaced = [...issues, ...warnings].filter(
      (issue) => issue.concept === null || !shown.has(issue.concept),
    );
  // The condition editor of alternative `literal` of chip `index`, whose
  // concept is `key`.
  const editor = (index: number, literal: number, key: string) => {
    const chip = chips[index],
      known = chip?.literals ?? [],
      current = known[literal],
      concept = lookup(key),
      failed = fetched[key];
    if (!concept)
      return failed && "error" in failed ? (
        <>
          <p className={styles.problem} role="alert">
            {failed.error}
          </p>
          <button type="button" className={styles.done} onClick={finishEditing}>
            Cancel
          </button>
        </>
      ) : (
        <p className={styles.hint} role="status">
          Loading {key}…
        </p>
      );
    return (
      concept && (
        <FilterEditor
          concept={concept}
          text={current && formatFilter(current.condition)}
          filter={current?.condition ?? null}
          onCommit={(text) => {
            const next = [...known],
              at = Math.min(literal, known.length);
            next[at] = { negated: current?.negated ?? false, condition: parseFilter(text) };
            commitChip(Math.min(index, texts.length), [formatLiterals(next)]);
          }}
          onDone={editing?.below ? finishEditing : undefined}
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
            const failures = chip.concepts.flatMap((key) => {
                const failed = fetched[key];
                return failed && "error" in failed ? [failed.error] : [];
              }),
              conditionLabel = (condition: Parameters<typeof filterLabel>[0]) =>
                filterLabel(condition, lookup(condition.concept)),
              label = chip.expression
                ? expressionLabel(chip.expression, lookup)
                : chip.text,
              notes = [...issues, ...warnings].filter(
                (issue) => issue.concept !== null && chip.concepts.includes(issue.concept),
              ),
              open = editing?.index === index && !editing.below;
            return (
              <li
                key={index}
                className={styles.chip}
                data-problem={chip.error !== undefined || notes.length > 0}
              >
                <div className={styles.chipRow}>
                  <button
                    type="button"
                    id={chipId(index)}
                    className={styles.chipLabel}
                    aria-expanded={open}
                    onClick={() => {
                      setPicking(false);
                      // A one-condition chip opens straight into its editor.
                      const only =
                        chip.literals?.length === 1 ? chip.literals[0] : null;
                      setEditing(
                        open
                          ? null
                          : {
                              index,
                              literal: only ? 0 : null,
                              concept: only ? only.condition.concept : null,
                              isNew: false,
                              below: false,
                            },
                      );
                    }}
                  >
                    {label}
                  </button>
                  <button
                    type="button"
                    className={styles.remove}
                    aria-label={`Remove filter: ${label}`}
                    onClick={() => remove(index)}
                  >
                    ×
                  </button>
                </div>
                {chip.error && !open && <p className={styles.problem}>{chip.error}</p>}
                {failures.map((failure) => (
                  <p key={failure} className={styles.problem}>
                    {failure}
                  </p>
                ))}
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
                {open && (
                  <ChipEditor
                    text={chip.text}
                    wave={wave}
                    cohort={readScope(search).cohort}
                    literals={chip.literals}
                    error={chip.error}
                    label={conditionLabel}
                    concepts={concepts}
                    open={editing.literal}
                    editor={
                      editing.literal !== null &&
                      editing.concept !== null &&
                      editor(index, editing.literal, editing.concept)
                    }
                    onOpen={(literal) =>
                      setEditing({
                        index,
                        literal,
                        concept:
                          literal === null
                            ? null
                            : (chip.literals?.[literal]?.condition.concept ?? null),
                        isNew: false,
                        below: false,
                      })
                    }
                    onAlternative={(key) =>
                      setEditing({
                        index,
                        literal: chip.literals?.length ?? 0,
                        concept: key,
                        isNew: true,
                        below: false,
                      })
                    }
                    onLiterals={(literals) => {
                      // The open alternative keeps its editor: in place when a
                      // "not" was toggled, shifted when another was removed.
                      const before = chip.literals ?? [],
                        at = editing.literal,
                        openLiteral = at === null ? undefined : before[at],
                        kept =
                          openLiteral === undefined
                            ? null
                            : literals.length === before.length
                              ? at
                              : literals.includes(openLiteral)
                                ? literals.indexOf(openLiteral)
                                : null;
                      setEditing({
                        ...editing,
                        literal: kept,
                        concept: kept === null ? null : literals[kept].condition.concept,
                      });
                      commitChip(index, [formatLiterals(literals)]);
                    }}
                    onTexts={(replacement) => {
                      setEditing({ index, literal: null, concept: null, isNew: false, below: false });
                      commitChip(index, replacement);
                    }}
                    onDone={finishEditing}
                  />
                )}
              </li>
            );
          })}
        </ul>
      )}
      {editing?.below && (
        <div className={styles.chip}>
          {editing.concept && editor(editing.index, 0, editing.concept)}
        </div>
      )}
      {picking ? (
        <ConceptPicker
          concepts={concepts}
          onPick={(key) => {
            setPicking(false);
            setEditing({
              index: texts.length,
              literal: 0,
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
          onClick={(event) => {
            setEditing(null);
            if (event.button || event.metaKey || event.ctrlKey || event.shiftKey)
              return;
            event.preventDefault();
            navigate(event.currentTarget.getAttribute("href") ?? "/", {
              scroll: false,
            });
          }}
        >
          Clear filters
        </Link>
      )}
    </div>
  );
}

// The filters as read-only chips with readable labels ("Age 13–19"), for pages
// that show a selection without editing it. `texts` are the applied filters'
// canonical texts; concepts outside the curated list are fetched by key.
export function FilterSummary({
  concepts,
  texts,
}: {
  concepts: FilterConcept[];
  texts: readonly string[];
}) {
  const [fetched, setFetched] = useState<Record<string, FilterConcept>>({}),
    chips = texts.map(chipFor),
    known = (key: string) =>
      concepts.find((concept) => concept.key === key) ?? fetched[key],
    wanted = chips
      .flatMap((chip) => chip.concepts)
      .filter((key) => !known(key))
      .join("\n");
  useEffect(() => {
    for (const key of wanted ? wanted.split("\n") : [])
      conceptEntry(key).then(
        (entry) =>
          setFetched((all) => ({ ...all, [key]: toFilterConcept(entry) })),
        // An unreadable concept keeps its key as the label.
        () => undefined,
      );
  }, [wanted]);
  if (!chips.length)
    return <p className={styles.hint}>No filters: everyone in the cohort.</p>;
  return (
    <ul className={styles.summary} aria-label="Cohort filters">
      {chips.map((chip, index) => (
        <li key={index}>
          <Chip
            label={
              chip.expression ? expressionLabel(chip.expression, known) : chip.text
            }
          />
        </li>
      ))}
    </ul>
  );
}
