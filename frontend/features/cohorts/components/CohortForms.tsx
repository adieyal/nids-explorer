"use client";
import { useActionState, useEffect, useState, type ReactNode } from "react";
import { Button, Field, Select, Sheet, TextInput } from "@/ui";
import {
  combineCohorts,
  deleteCohort,
  duplicateCohort,
  renameCohort,
  restoreVersion,
  snapshotCohort,
} from "../actions";
import type { ActionState, CohortSummary } from "../api";
import styles from "./Cohorts.module.css";

// The cohort pages' interactive leaves: each is a form posting to a Server
// Action and showing what it answered.

type Action = (state: ActionState, form: FormData) => Promise<ActionState>;
const IDLE: ActionState = { status: "idle" };

// Hidden form fields.
function Hidden({ values }: { values: Record<string, string | number> }) {
  return Object.entries(values).map(([name, value]) => (
    <input key={name} type="hidden" name={name} value={value} />
  ));
}

// What a failed action said, with the API's issues. A stale version is a
// warning rather than an error: the page has re-rendered with the new one.
export function ActionMessage({ state }: { state: ActionState }) {
  if (state.status !== "failed") return null;
  return (
    <div className={state.stale ? styles.stale : styles.failed} role="alert">
      <p>{state.message}</p>
      {state.issues.length ? (
        <ul>
          {state.issues.map((issue, index) => (
            <li key={index}>
              {issue.concept ? `${issue.concept}: ` : ""}
              {issue.message}
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

// A button that opens a sheet holding a form for `action`; it closes when the
// action is done (actions that move to another page redirect instead).
function SheetForm({
  label,
  title,
  action,
  hidden,
  submit,
  variant = "secondary",
  children,
}: {
  label: string;
  title: string;
  action: Action;
  hidden: Record<string, string | number>;
  submit: string;
  variant?: "secondary" | "ghost" | "danger";
  children?: ReactNode;
}) {
  const [open, setOpen] = useState(false),
    [state, dispatch, pending] = useActionState(action, IDLE);
  useEffect(() => {
    if (state.status === "done") setOpen(false);
  }, [state]);
  return (
    <>
      <Button size="sm" variant={variant} onClick={() => setOpen(true)}>
        {label}
      </Button>
      <Sheet open={open} onClose={() => setOpen(false)} title={title}>
        <form className={styles.sheetForm} action={dispatch}>
          <Hidden values={hidden} />
          {children}
          <ActionMessage state={state} />
          <div>
            <Button
              type="submit"
              variant={variant === "danger" ? "danger" : "primary"}
              pending={pending}
            >
              {submit}
            </Button>
          </div>
        </form>
      </Sheet>
    </>
  );
}

function NameField({ defaultValue }: { defaultValue: string }) {
  return (
    <Field label="Name" hint="Up to 80 characters; names are unique.">
      <TextInput name="name" required maxLength={80} defaultValue={defaultValue} />
    </Field>
  );
}

// Rename, duplicate, snapshot and delete for one cohort.
export function CohortMenu({
  cohort,
  invalid,
}: {
  cohort: Pick<CohortSummary, "id" | "name" | "kind" | "version">;
  invalid: boolean;
}) {
  const ids = { id: cohort.id };
  return (
    <div className={styles.menu}>
      <SheetForm
        label="Rename"
        title={`Rename “${cohort.name}”`}
        action={renameCohort}
        hidden={{ ...ids, expected_version: cohort.version }}
        submit="Rename"
        variant="ghost"
      >
        <NameField defaultValue={cohort.name} />
      </SheetForm>
      <SheetForm
        label="Duplicate"
        title={`Duplicate “${cohort.name}”`}
        action={duplicateCohort}
        hidden={ids}
        submit="Duplicate"
        variant="ghost"
      >
        <p>
          {cohort.kind === "dynamic"
            ? "The copy keeps the same rule and wave."
            : "The copy keeps the same people and origin."}
        </p>
        <NameField defaultValue={`${cohort.name} (copy)`} />
      </SheetForm>
      {cohort.kind === "dynamic" && !invalid && (
        <SheetForm
          label="Snapshot"
          title={`Snapshot “${cohort.name}”`}
          action={snapshotCohort}
          hidden={ids}
          submit="Save snapshot"
          variant="ghost"
        >
          <p>
            Saves the people the rule selects now, by person ID. Later edits to
            the rule do not change the snapshot.
          </p>
          <NameField defaultValue={`${cohort.name} (snapshot)`} />
        </SheetForm>
      )}
      <SheetForm
        label="Delete"
        title={`Delete “${cohort.name}”?`}
        action={deleteCohort}
        hidden={ids}
        submit="Delete cohort"
        variant="danger"
      >
        <p>
          The cohort and its versions are deleted. Links that name it will show
          that it no longer exists; set operations that used it keep its name.
        </p>
      </SheetForm>
    </div>
  );
}

const OPERATIONS = [
  ["union", "A or B (union)"],
  ["intersection", "A and B (intersection)"],
  ["difference", "A but not B (difference)"],
] as const;

// Combines two saved cohorts into a new snapshot.
export function CombineForm({ cohorts }: { cohorts: CohortSummary[] }) {
  const [state, dispatch, pending] = useActionState(combineCohorts, IDLE);
  const options = cohorts.map((cohort) => (
    <option key={cohort.id} value={cohort.id}>
      {cohort.name}
    </option>
  ));
  return (
    <form className={styles.combine} action={dispatch}>
      <Field label="Cohort A">
        <Select name="a" required defaultValue={cohorts[0]?.id}>
          {options}
        </Select>
      </Field>
      <Field label="Operation">
        <Select name="operation" defaultValue="intersection">
          {OPERATIONS.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </Select>
      </Field>
      <Field label="Cohort B">
        <Select name="b" required defaultValue={cohorts[1]?.id}>
          {options}
        </Select>
      </Field>
      <Field label="New cohort name">
        <TextInput name="name" required maxLength={80} />
      </Field>
      <div className={styles.combineSubmit}>
        <Button type="submit" variant="primary" pending={pending}>
          Combine
        </Button>
      </div>
      <ActionMessage state={state} />
    </form>
  );
}

// Restores an old version as a new one.
export function RestoreButton({
  id,
  version,
  expected,
}: {
  id: string;
  version: number;
  expected: number;
}) {
  const [state, dispatch, pending] = useActionState(restoreVersion, IDLE);
  return (
    <form action={dispatch} className={styles.restore}>
      <Hidden values={{ id, version, expected_version: expected }} />
      <Button type="submit" size="sm" variant="ghost" pending={pending}>
        Restore
      </Button>
      <ActionMessage state={state} />
    </form>
  );
}
