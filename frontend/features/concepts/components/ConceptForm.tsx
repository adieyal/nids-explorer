"use client";
import { useActionState, useState } from "react";
import { RuleEditor, type DefinitionCheck } from "@/features/rules";
import { Button, Field, Panel, TextInput } from "@/ui";
import { createConcept, updateConcept, type ConceptActionState } from "../actions";
import type { UserConcept } from "../api";
import { ENTITY_LABELS, KIND_LABELS } from "../labels";
import styles from "./Concepts.module.css";

const IDLE: ConceptActionState = { status: "idle" };

// What a failed action said, with the API's issues.
export function ActionMessage({ state }: { state: ConceptActionState }) {
  if (state.status !== "failed") return null;
  return (
    <div className={styles.failed} role="alert">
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

// The concept form (docs/design/phase5.md §9.3): key (new concepts only),
// title, unit and note, and the definition in the rule editor's definition
// mode, with what the check inferred: kind, unit, entity and waves. `concept`
// is the user concept being edited, absent for a new one; its key is fixed.
// `copy` starts a new concept from a curated one's title and definition
// (docs/design/phase6.md §5.1). The wave and cohort props of the editor mean nothing in definition mode.
export function ConceptForm({
  concept,
  copy,
}: {
  concept?: UserConcept;
  copy?: { title: string; definition: string };
}) {
  const [state, dispatch, pending] = useActionState(
      concept ? updateConcept : createConcept,
      IDLE,
    ),
    [definition, setDefinition] = useState(concept?.definition ?? copy?.definition ?? ""),
    [check, setCheck] = useState<DefinitionCheck | null>(null),
    ready = check?.ok === true;
  return (
    <form className={styles.form} action={dispatch}>
      {concept?.status === "invalid" && (
        <section className={styles.problem} aria-labelledby="repair-heading">
          <h2 id="repair-heading">Why this concept needs repair</h2>
          <p>
            {concept.definition === null
              ? "Its saved definition cannot be read, so the editor starts empty. Write the definition again."
              : "Its saved definition no longer checks. Fix it, then save."}
          </p>
          {concept.issues.length > 0 && (
            <ul>
              {concept.issues.map((issue, index) => (
                <li key={index}>
                  {issue.concept ? `${issue.concept}: ` : ""}
                  {issue.message}
                </li>
              ))}
            </ul>
          )}
        </section>
      )}
      {concept ? (
        <input type="hidden" name="key" value={concept.key} />
      ) : (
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
      )}
      <Field label="Title" hint="Up to 80 characters.">
        <TextInput name="title" required maxLength={80} defaultValue={concept?.title ?? copy?.title ?? ""} />
      </Field>
      <Field
        label="Unit"
        hint={
          check?.unit
            ? `Optional. Left empty, the unit is “${check.unit}”, inferred from the definition.`
            : "Optional. Left empty, the unit is inferred from the definition."
        }
      >
        <TextInput name="unit" defaultValue={concept?.unit ?? ""} />
      </Field>
      <Field label="Note" hint="Optional.">
        <TextInput name="note" defaultValue={concept?.note ?? ""} />
      </Field>
      <Panel title="Definition">
        <div className={styles.panels}>
          <p className={styles.hint}>
            A formula such as <code>household_income / household_residents</code>, or a rule such
            as <code>age in 13..19 and employment_status = employed</code>, which makes a yes/no
            concept. Press Ctrl+Space for suggestions.
          </p>
          <RuleEditor
            value={definition}
            mode="definition"
            wave={1}
            cohort={null}
            conceptKey={concept?.key}
            onChange={setDefinition}
            onCheck={setCheck}
          />
          <input type="hidden" name="definition" value={definition} />
          {check && <Inferred check={check} />}
        </div>
      </Panel>
      <ActionMessage state={state} />
      <div className={styles.actions}>
        <Button type="submit" variant="primary" pending={pending} disabled={!ready}>
          {concept ? "Save changes" : "Save concept"}
        </Button>
        {!ready && <span className={styles.hint}>Saving needs a definition that checks.</span>}
      </div>
    </form>
  );
}

// The check's answer: what the definition yields, or why it doesn't.
function Inferred({ check }: { check: DefinitionCheck }) {
  return (
    <>
      {check.ok && check.kind && check.entity && check.waves && (
        <dl className={styles.inferred} aria-label="Inferred from the definition">
          <dt>Kind</dt>
          <dd>{KIND_LABELS[check.kind]}</dd>
          <dt>Unit</dt>
          <dd>{check.unit ?? "none"}</dd>
          <dt>Entity</dt>
          <dd>{ENTITY_LABELS[check.entity]}</dd>
          <dt>Waves</dt>
          <dd>{check.waves.length > 0 ? check.waves.join(", ") : "none"}</dd>
          {check.states && (
            <>
              <dt>States</dt>
              <dd>{check.states.map((state) => state.label).join(", ")}</dd>
            </>
          )}
        </dl>
      )}
      {check.errors.length > 0 && (
        <div className={styles.failed} role="alert">
          <ul>
            {check.errors.map((item, index) => (
              <li key={index}>{item.message}</li>
            ))}
          </ul>
        </div>
      )}
      {check.warnings.length > 0 && (
        <div className={styles.warnings}>
          <ul>
            {check.warnings.map((item, index) => (
              <li key={index}>{item.message}</li>
            ))}
          </ul>
        </div>
      )}
    </>
  );
}
