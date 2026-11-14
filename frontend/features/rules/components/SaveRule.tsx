"use client";
import { useActionState } from "react";
import { Button, Field, Panel, TextInput } from "@/ui";
import { saveCohort, saveConcept, type SaveState } from "../actions";
import type { RuleCheck } from "../api";
import styles from "./Rules.module.css";

const IDLE: SaveState = { status: "idle" };

// "Save as cohort" and "Save as concept" (docs/design/phase5.md §9.2, §8.3).
// Both save what the last check answered: the cohort its compact `filters`,
// the concept its readable text, which as a predicate defines a flag. Until
// the rule checks there is nothing to save.
export function SaveRule({ result, wave }: { result: RuleCheck | null; wave: number }) {
  const checked = result?.ok && result.filters !== null && result.readable !== null ? result : null;
  return (
    <div className={styles.saves}>
      <SaveCohort filters={checked?.filters ?? null} wave={wave} />
      <SaveConcept readable={checked?.readable ?? null} />
    </div>
  );
}

function SaveCohort({ filters, wave }: { filters: string[] | null; wave: number }) {
  const [state, dispatch, pending] = useActionState(saveCohort, IDLE);
  return (
    <Panel title="Save as cohort">
      <form className={styles.form} action={dispatch}>
        <input type="hidden" name="wave" value={wave} />
        {filters?.map((text, index) => <input key={index} type="hidden" name="f" value={text} />)}
        <Field label="Name" hint="Up to 80 characters; names are unique.">
          <TextInput name="name" required maxLength={80} />
        </Field>
        <fieldset className={styles.kinds}>
          <legend>Kind</legend>
          <label>
            <input type="radio" name="kind" value="dynamic" defaultChecked />
            <span>
              <strong>Dynamic</strong> · the rule is kept and re-applied wherever the cohort is used
            </span>
          </label>
          <label>
            <input type="radio" name="kind" value="snapshot" />
            <span>
              <strong>Snapshot</strong> · freezes today’s matching people by person ID
            </span>
          </label>
        </fieldset>
        <Failure state={state} />
        <SaveButton ready={filters !== null} pending={pending} label="Save cohort" />
      </form>
    </Panel>
  );
}

function SaveConcept({ readable }: { readable: string | null }) {
  const [state, dispatch, pending] = useActionState(saveConcept, IDLE);
  return (
    <Panel title="Save as concept">
      <form className={styles.form} action={dispatch}>
        <input type="hidden" name="definition" value={readable ?? ""} />
        <p className={styles.hint}>
          A yes/no concept: yes for the people the rule selects, no for the others.
        </p>
        <Field
          label={
            <>
              Key, after <code>my.</code>
            </>
          }
          hint="Lowercase letters, digits and _; it can’t be changed later."
        >
          <TextInput name="key" required maxLength={45} pattern="[a-z][a-z0-9_]*" />
        </Field>
        <Field label="Title" hint="Up to 80 characters.">
          <TextInput name="title" required maxLength={80} />
        </Field>
        <Field label="Unit" hint="Optional.">
          <TextInput name="unit" />
        </Field>
        <Field label="Note" hint="Optional.">
          <TextInput name="note" />
        </Field>
        <Failure state={state} />
        <SaveButton ready={readable !== null} pending={pending} label="Save concept" />
      </form>
    </Panel>
  );
}

function SaveButton({ ready, pending, label }: { ready: boolean; pending: boolean; label: string }) {
  return (
    <div className={styles.actions}>
      <Button type="submit" variant="secondary" pending={pending} disabled={!ready}>
        {label}
      </Button>
      {!ready && <span className={styles.hint}>Saving needs a rule that checks.</span>}
    </div>
  );
}

function Failure({ state }: { state: SaveState }) {
  if (state.status !== "failed") return null;
  return (
    <div className={styles.errors} role="alert">
      <p>{state.message}</p>
      {state.issues.length > 0 && (
        <ul>
          {state.issues.map((issue, index) => (
            <li key={index}>
              {issue.concept ? `${issue.concept}: ` : ""}
              {issue.message}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
