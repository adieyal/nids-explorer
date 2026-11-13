import Link from "next/link";
import type { ReactNode } from "react";
import { FilterSummary, type FilterConcept } from "@/features/filters";
import { withScope, type Scope } from "@/lib/scope";
import { Button, Panel, formatNumber } from "@/ui";
import type { CohortDetail as Detail, Origin, Version } from "../api";
import { CohortMenu, RestoreButton } from "./CohortForms";
import { cohortHref, scopedHref } from "./CohortList";
import styles from "./Cohorts.module.css";

const OPERATION_WORDS = {
  union: "everyone in either",
  intersection: "everyone in both",
  difference: "everyone in the first but not the second",
} as const;

const CHANGE_WORDS = {
  created: "Created",
  edited: "Edited",
  restored: "Restored",
  imported: "Imported from the old saved cohorts",
} as const;

// The overview URL that opens a rule in the filters, in `scope`.
function ruleHref(wave: number, filters: readonly string[], scope: Scope) {
  const query = withScope(new URLSearchParams({ wave: String(wave) }), scope);
  for (const text of filters) query.append("f", text);
  return `/?${query}`;
}

// A cohort's page actions: open, follow, edit and the menu.
export function CohortActions({ cohort }: { cohort: Detail }) {
  const invalid = cohort.status === "invalid";
  return (
    <div className={styles.rowActions}>
      {!invalid && (
        <>
          <Button variant="primary" href={scopedHref("/", cohort.id)}>
            Open in overview
          </Button>
          <Button href={scopedHref("/cohort", cohort.id)}>Follow over time</Button>
        </>
      )}
      <Button variant={invalid ? "primary" : "ghost"} href={`${cohortHref(cohort.id)}/edit`}>
        {invalid ? "Repair the rule" : "Edit"}
      </Button>
      <CohortMenu cohort={cohort} invalid={invalid} />
    </div>
  );
}

// The page body: what defines the cohort (its rule, or a snapshot's origin),
// its versions, and `members` (the members table or why it is unavailable).
export function CohortDetail({
  cohort,
  versions,
  concepts,
  scope,
  members,
}: {
  cohort: Detail;
  versions: Version[];
  concepts: FilterConcept[];
  scope: Scope;
  members: ReactNode;
}) {
  // An invalid cohort leads with why its members are unavailable.
  const invalid = cohort.status === "invalid";
  return (
    <div className={styles.detail}>
      {invalid && members}
      {cohort.warnings.length ? (
        <ul className={styles.warnings}>
          {cohort.warnings.map((warning, index) => (
            <li key={index}>
              {warning.concept ? `${warning.concept}: ` : ""}
              {warning.message}
            </li>
          ))}
        </ul>
      ) : null}
      {cohort.kind === "dynamic" ? (
        <Panel title="Rule">
          {cohort.filters === null ? (
            <p className={styles.hint}>
              This cohort’s rule was saved in a form this version cannot read.
              Build a new rule in the editor, or restore a version below.
            </p>
          ) : (
            <>
              <p className={styles.hint}>
                People with a record in wave {cohort.wave} who match:
              </p>
              <FilterSummary concepts={concepts} texts={cohort.filters} />
            </>
          )}
        </Panel>
      ) : (
        <Panel title="Origin">
          {cohort.origin ? (
            <OriginView origin={cohort.origin} concepts={concepts} scope={scope} />
          ) : (
            <p className={styles.hint}>No origin was recorded.</p>
          )}
        </Panel>
      )}
      <Panel title="Versions" as="section">
        <ol className={styles.versions} id="versions">
          {versions.map((entry) => (
            <li key={entry.version}>
              <div className={styles.versionHead}>
                <strong>Version {entry.version}</strong>
                <span className={styles.muted}>
                  {CHANGE_WORDS[entry.change]}
                  {entry.from_version ? ` from version ${entry.from_version}` : ""} ·{" "}
                  wave {entry.wave} · {entry.created.slice(0, 16).replace("T", " ")}
                </span>
                {entry.version === cohort.version ? (
                  <span className={styles.badgeQuiet}>Current</span>
                ) : (
                  <RestoreButton
                    id={cohort.id}
                    version={entry.version}
                    expected={cohort.version}
                  />
                )}
              </div>
              {cohort.kind === "dynamic" &&
                (entry.filters === null ? (
                  <p className={styles.hint}>Its rule cannot be read.</p>
                ) : (
                  <FilterSummary concepts={concepts} texts={entry.filters} />
                ))}
            </li>
          ))}
        </ol>
      </Panel>
      {!invalid && members}
    </div>
  );
}

function OriginView({
  origin,
  concepts,
  scope,
}: {
  origin: Origin;
  concepts: FilterConcept[];
  scope: Scope;
}) {
  if (origin.kind === "set") {
    const [a, b] = origin.operands;
    return (
      <>
        <p>
          The {OPERATION_WORDS[origin.operation]} of these cohorts, as they were
          when combined:
        </p>
        <ol className={styles.operands}>
          {[a, b].map((operand) => (
            <li key={operand.id + operand.version}>
              {operand.deleted ? (
                <span>{operand.name}</span>
              ) : (
                <Link href={cohortHref(operand.id)}>{operand.name}</Link>
              )}
              <span className={styles.muted}>
                {" "}
                · version {operand.version}
                {operand.deleted ? " · since deleted" : ""}
              </span>
            </li>
          ))}
        </ol>
      </>
    );
  }
  return (
    <>
      <p>
        The people who matched this rule in wave {origin.wave}
        {origin.source ? (
          <>
            {" "}
            as cohort{" "}
            {origin.source.deleted ? (
              origin.source.name
            ) : (
              <Link href={cohortHref(origin.source.id)}>{origin.source.name}</Link>
            )}{" "}
            (version {origin.source.version}
            {origin.source.deleted ? ", since deleted" : ""})
          </>
        ) : null}
        , frozen by person ID.
      </p>
      {origin.filters === null ? (
        <p className={styles.hint}>The rule was saved in a form this version cannot read.</p>
      ) : (
        <>
          <FilterSummary concepts={concepts} texts={origin.filters} />
          <div>
            <Button size="sm" href={ruleHref(origin.wave, origin.filters, scope)}>
              Open rule in filters
            </Button>
          </div>
        </>
      )}
    </>
  );
}

// The detail page's description line.
export function cohortDescription(cohort: Detail): string {
  const kind = cohort.kind === "dynamic" ? "Dynamic" : "Snapshot",
    people =
      cohort.count === null
        ? cohort.status === "invalid"
          ? "needs repair"
          : "not counted"
        : `${formatNumber(cohort.count)} people`;
  return `${kind} · wave ${cohort.wave} · ${people} · version ${cohort.version}`;
}
