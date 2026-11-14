import { useEffect, useRef, useState } from "react";
import { MISSING_REASON_LABELS, missingReasonSchema } from "@/lib/api";
import { Field, Select } from "@/ui";
import { RELATIVE_LABELS, type FilterConcept } from "../labels";
import {
  RELATIVES,
  formatFilter,
  formatNumber,
  type Filter,
  type Relative,
  type WaveRef,
} from "@/features/language";
import styles from "./Filters.module.css";

// Number inputs commit after typing pauses, as the old filter form did.
const TYPING_DELAY = 320;

// The editor's own state: every kind's fields, so switching between "has a
// value" and "is missing" keeps what was entered. Bounds stay text while typed.
type Draft = {
  missing: boolean;
  reasons: string[];
  states: string[];
  minimum: string;
  maximum: string;
  upperInclusive: boolean;
  at: WaveRef;
  // Whose value is read; null is the person's own.
  of: Relative | null;
};

function draftFrom(filter: Filter | null): Draft {
  const draft: Draft = {
    missing: false,
    reasons: [],
    states: [],
    minimum: "",
    maximum: "",
    upperInclusive: true,
    at: filter?.at ?? "view",
    of: filter?.of ?? null,
  };
  switch (filter?.kind) {
    case "in":
      return { ...draft, states: filter.states };
    case "range":
      return {
        ...draft,
        minimum: filter.minimum === null ? "" : formatNumber(filter.minimum),
        maximum: filter.maximum === null ? "" : formatNumber(filter.maximum),
        upperInclusive: filter.upperInclusive,
      };
    case "missing":
      return { ...draft, missing: true, reasons: filter.reasons };
    default:
      return draft;
  }
}

// The filter the draft describes, or why it does not describe one yet.
function filterFrom(draft: Draft, concept: FilterConcept): Filter | string {
  const { key } = concept,
    { at } = draft,
    of = draft.of ? { of: draft.of } : {};
  if (draft.missing) {
    const known: string[] = missingReasonSchema.options;
    const reasons = [
      ...known.filter((reason) => draft.reasons.includes(reason)),
      ...draft.reasons.filter((reason) => !known.includes(reason)),
    ];
    return { kind: "missing", concept: key, reasons, at, ...of };
  }
  if (concept.kind === "category") {
    const known = concept.states.map((state) => state.key);
    const states = [
      ...known.filter((state) => draft.states.includes(state)),
      ...draft.states.filter((state) => !known.includes(state)),
    ];
    return states.length
      ? { kind: "in", concept: key, states, at, ...of }
      : "Choose at least one value.";
  }
  const minimum = bound(draft.minimum),
    maximum = bound(draft.maximum);
  if (Number.isNaN(minimum) || Number.isNaN(maximum))
    return "Bounds must be numbers.";
  if (minimum === null && maximum === null)
    return "Enter a minimum, a maximum or both.";
  return {
    kind: "range",
    concept: key,
    minimum,
    maximum,
    upperInclusive: maximum === null || draft.upperInclusive,
    at,
    ...of,
  };
}

function bound(text: string): number | null {
  if (!text.trim()) return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : NaN;
}

const toggled = (values: string[], value: string, on: boolean) =>
  on ? [...values, value] : values.filter((known) => known !== value);

// Edits one filter. Every complete change is committed at once (bounds after a
// pause in typing); an incomplete one is explained and not committed. `text`
// is the filter's current URL form, undefined for a filter not yet added.
// `onDone` adds a "Done" button; inside a chip editor, whose own "Done" closes
// the chip, it is left out.
export function FilterEditor({
  concept,
  text,
  filter,
  onCommit,
  onDone,
}: {
  concept: FilterConcept;
  text: string | undefined;
  filter: Filter | null;
  onCommit: (text: string) => void;
  onDone?: () => void;
}) {
  const [draft, setDraft] = useState(() => draftFrom(filter)),
    committed = useRef(text),
    latestCommit = useRef(onCommit),
    timer = useRef<ReturnType<typeof setTimeout> | null>(null),
    first = useRef<HTMLFieldSetElement>(null);
  useEffect(() => {
    latestCommit.current = onCommit;
  });
  // The URL changed by other means (Back, Forward): show what it now holds.
  useEffect(() => {
    if (text !== committed.current) {
      committed.current = text;
      setDraft(draftFrom(filter));
    }
  }, [text, filter]);
  useEffect(() => {
    first.current?.querySelector<HTMLElement>("input, select")?.focus();
    return () => {
      if (timer.current) clearTimeout(timer.current);
    };
  }, []);
  const result = filterFrom(draft, concept);

  function change(next: Draft, delay = 0) {
    setDraft(next);
    if (timer.current) clearTimeout(timer.current);
    const outcome = filterFrom(next, concept);
    if (typeof outcome === "string") return;
    const commit = () => {
      const written = formatFilter(outcome);
      if (written === committed.current) return;
      committed.current = written;
      latestCommit.current(written);
    };
    if (delay) timer.current = setTimeout(commit, delay);
    else commit();
  }

  const knownStates = concept.states.map((state) => state.key),
    unknownStates = draft.states.filter((state) => !knownStates.includes(state)),
    knownReasons: string[] = missingReasonSchema.options,
    unknownReasons = draft.reasons.filter(
      (reason) => !knownReasons.includes(reason),
    ),
    valueLabel = concept.kind === "category" ? "Is one of" : "In a range";
  return (
    <div className={styles.editor}>
      <fieldset ref={first} className={styles.mode}>
        <legend>{concept.title}</legend>
        <label>
          <input
            type="radio"
            checked={!draft.missing}
            onChange={() => change({ ...draft, missing: false })}
          />
          {valueLabel}
        </label>
        <label>
          <input
            type="radio"
            checked={draft.missing}
            onChange={() => change({ ...draft, missing: true })}
          />
          Is missing
        </label>
      </fieldset>
      {draft.missing ? (
        <fieldset className={styles.options}>
          <legend>Missing because (none ticked: any reason)</legend>
          {missingReasonSchema.options.map((reason) => (
            <label key={reason}>
              <input
                type="checkbox"
                checked={draft.reasons.includes(reason)}
                onChange={(event) =>
                  change({
                    ...draft,
                    reasons: toggled(draft.reasons, reason, event.target.checked),
                  })
                }
              />
              {MISSING_REASON_LABELS[reason]}
            </label>
          ))}
          {unknownReasons.map((reason) => (
            <label key={reason}>
              <input
                type="checkbox"
                checked
                onChange={() =>
                  change({
                    ...draft,
                    reasons: toggled(draft.reasons, reason, false),
                  })
                }
              />
              {reason} (unknown reason)
            </label>
          ))}
        </fieldset>
      ) : concept.kind === "category" ? (
        <fieldset className={styles.options}>
          <legend>Values</legend>
          {concept.states.map((state) => (
            <label key={state.key}>
              <input
                type="checkbox"
                checked={draft.states.includes(state.key)}
                onChange={(event) =>
                  change({
                    ...draft,
                    states: toggled(draft.states, state.key, event.target.checked),
                  })
                }
              />
              {state.label}
            </label>
          ))}
          {unknownStates.map((state) => (
            <label key={state}>
              <input
                type="checkbox"
                checked
                onChange={() =>
                  change({
                    ...draft,
                    states: toggled(draft.states, state, false),
                  })
                }
              />
              {state} (unknown value)
            </label>
          ))}
        </fieldset>
      ) : (
        <fieldset className={styles.bounds}>
          <legend>Range{concept.kind === "money" ? " (rand)" : ""}</legend>
          <label>
            Minimum
            <input
              type="number"
              step="any"
              inputMode="decimal"
              placeholder="Any"
              value={draft.minimum}
              onChange={(event) =>
                change({ ...draft, minimum: event.target.value }, TYPING_DELAY)
              }
            />
          </label>
          <label>
            Maximum
            <input
              type="number"
              step="any"
              inputMode="decimal"
              placeholder="Any"
              value={draft.maximum}
              onChange={(event) =>
                change({ ...draft, maximum: event.target.value }, TYPING_DELAY)
              }
            />
          </label>
          <label className={styles.inline}>
            <input
              type="checkbox"
              checked={draft.upperInclusive}
              onChange={(event) =>
                change({ ...draft, upperInclusive: event.target.checked })
              }
            />
            Include the maximum
          </label>
        </fieldset>
      )}
      <label className={styles.wave}>
        Wave
        <select
          value={String(draft.at)}
          onChange={(event) =>
            change({
              ...draft,
              at:
                event.target.value === "view"
                  ? "view"
                  : Number(event.target.value),
            })
          }
        >
          <option value="view">Viewed wave</option>
          {[1, 2, 3, 4].map((wave) => (
            <option key={wave} value={wave}>
              Wave {wave}
            </option>
          ))}
          {typeof draft.at === "number" && ![1, 2, 3, 4].includes(draft.at) && (
            <option value={draft.at}>Wave {draft.at}</option>
          )}
        </select>
      </label>
      <Field label="Whose value">
        <Select
          value={draft.of ?? ""}
          onChange={(event) =>
            change({ ...draft, of: (event.target.value || null) as Relative | null })
          }
        >
          <option value="">Person</option>
          {RELATIVES.map((relative) => (
            <option key={relative} value={relative}>
              {RELATIVE_LABELS[relative]}
            </option>
          ))}
        </Select>
      </Field>
      {typeof result === "string" && (
        <p className={styles.hint} role="status">
          {result}
          {text === undefined ? " The filter is added once it is complete." : ""}
        </p>
      )}
      {onDone && (
        <button type="button" className={styles.done} onClick={onDone}>
          Done
        </button>
      )}
    </div>
  );
}
