"use client";
import { useActionState } from "react";
import { FilterChips, type FilterConcept } from "@/features/filters";
import type { Issue } from "@/lib/api";
import { Button, Field, Panel, TextInput, formatNumber } from "@/ui";
import { createCohort, updateCohort } from "../actions";
import type { ActionState, CohortDetail } from "../api";
import { ActionMessage } from "./CohortForms";
import styles from "./Cohorts.module.css";

const IDLE: ActionState = { status: "idle" };

// The cohort editor (docs/design/phase4.md §8.3). Its URL is its state: the
// wave and the f= filters, which the filter chips edit in place, so the server
// re-renders the live `count` on every change. The form adds the name (and,
// for a new cohort, the kind) and saves through a Server Action. `cohort` is
// the cohort being edited, absent for a new one; a snapshot's members are
// fixed, so only its name and wave are edited.
export function CohortEditor({
  cohort,
  wave,
  filters,
  count,
  countIssues,
  concepts,
}: {
  cohort?: Pick<CohortDetail, "id" | "name" | "kind" | "version" | "status" | "issues" | "filters">;
  wave: number;
  filters: string[];
  count: number | null;
  countIssues: Issue[];
  concepts: FilterConcept[];
}) {
  const [state, dispatch, pending] = useActionState(
      cohort ? updateCohort : createCohort,
      IDLE,
    ),
    snapshot = cohort?.kind === "snapshot";
  return (
    <div className={styles.editor}>
      {cohort?.status === "invalid" && (
        <section className={styles.problem} aria-labelledby="repair-heading">
          <h2 id="repair-heading">Why this cohort needs repair</h2>
          <p>
            {cohort.filters === null
              ? "Its saved rule cannot be read, so the editor starts empty. Build the rule again, or restore a version from the cohort’s page."
              : "Its saved rule no longer validates. Fix or remove the filters marked below, then save."}
          </p>
          {cohort.issues.length ? (
            <ul className={styles.issues}>
              {cohort.issues.map((issue, index) => (
                <li key={index}>
                  {issue.concept ? <code>{issue.concept}</code> : null}
                  {issue.concept ? ": " : ""}
                  {issue.message}
                </li>
              ))}
            </ul>
          ) : null}
        </section>
      )}
      {!snapshot && (
        <Panel title="Rule">
          <p className={styles.hint}>
            People with a record in wave {wave} who match every filter. Each
            filter may hold alternatives (or) and exclusions (not).
          </p>
          <FilterChips
            concepts={concepts}
            predicate={undefined}
            current={false}
            issues={countIssues}
            wave={wave}
          />
          <p className={styles.count} aria-live="polite">
            {count === null
              ? "The rule cannot be counted until its filters are fixed."
              : `${formatNumber(count)} people in wave ${wave} match this rule.`}
          </p>
        </Panel>
      )}
      <Panel title={cohort ? "Save changes" : "Save as a cohort"}>
        <form className={styles.saveForm} action={dispatch}>
          <input type="hidden" name="wave" value={wave} />
          {filters.map((text, index) => (
            <input key={index} type="hidden" name="f" value={text} />
          ))}
          {cohort && (
            <>
              <input type="hidden" name="id" value={cohort.id} />
              <input type="hidden" name="kind" value={cohort.kind} />
              <input type="hidden" name="expected_version" value={cohort.version} />
            </>
          )}
          <Field label="Name" hint="Up to 80 characters; names are unique.">
            <TextInput
              name="name"
              required
              maxLength={80}
              defaultValue={cohort?.name ?? ""}
            />
          </Field>
          {!cohort && (
            <fieldset className={styles.kinds}>
              <legend>Kind</legend>
              <label>
                <input type="radio" name="kind" value="dynamic" defaultChecked />
                <span>
                  <strong>Dynamic</strong> · the rule is kept and re-applied to
                  the survey wherever the cohort is used
                </span>
              </label>
              <label>
                <input type="radio" name="kind" value="snapshot" />
                <span>
                  <strong>Snapshot</strong> · freezes the{" "}
                  {count === null ? "matching" : formatNumber(count)} people by
                  person ID; later rule changes do not affect it
                </span>
              </label>
            </fieldset>
          )}
          {snapshot && (
            <p className={styles.hint}>
              A snapshot’s people are fixed. Its wave is the baseline that pages
              follow them from; changing it changes no one.
            </p>
          )}
          {cohort && !snapshot && (
            <p className={styles.hint}>
              Saving a changed rule or wave adds version {cohort.version + 1};
              links to this cohort use the new version at once.
            </p>
          )}
          <ActionMessage state={state} />
          <div>
            <Button type="submit" variant="primary" pending={pending}>
              {cohort ? "Save changes" : "Save cohort"}
            </Button>
          </div>
        </form>
      </Panel>
    </div>
  );
}
