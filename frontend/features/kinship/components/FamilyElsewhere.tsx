import Link from "next/link";
import type { ReactNode } from "react";
import { href, MISSING_REASON_LABELS } from "@/lib/api";
import { Panel, WAVES, type Wave } from "@/ui";
import { WaveGrid, type WaveGridGap, type WaveGridRow } from "@/ui/charts";
import { RELATIONS, type Relation, type Relatives } from "../api";
import styles from "./FamilyElsewhere.module.css";

type Entry = Relatives["waves"][number]["relatives"][number];

const ROW_LABELS: Record<Relation, string> = {
  mother: "Mother",
  father: "Father",
  partner: "Partner",
};
const STATUS_LABELS: Record<NonNullable<Entry["status"]>, string> = {
  co_resident: "Same household",
  in_other_household: "Other household",
  absent: "Absent",
  deceased: "Deceased",
  no_partner: "No partner",
};
// The person has no record in the wave: one hatched cell down the column, as
// on the person timeline.
const NO_RECORD: WaveGridGap = { label: "No wave evidence", swatch: "missing" };

// A missing value: its reason beside a neutral swatch. "No record" is hatched,
// a missing code is solid, as on the timeline.
function Missing({ hatched, children }: { hatched: boolean; children: ReactNode }) {
  return (
    <span className={styles.missing}>
      <i className={styles.swatch} data-hatched={hatched ? "" : undefined} aria-hidden="true" />
      {children}
    </span>
  );
}

function cell(entry: Entry | undefined, wave: number, scope: URLSearchParams): ReactNode {
  // A relation the API left out: no ID and no roster code in this wave.
  if (!entry) return <Missing hatched>Not recorded</Missing>;
  if (entry.status === null) {
    if (entry.missing === undefined) throw new Error("A relative without a status has no missing reason.");
    return (
      <Missing hatched={entry.missing === "no_record"}>{MISSING_REASON_LABELS[entry.missing]}</Missing>
    );
  }
  const otherHousehold = entry.status === "in_other_household";
  return (
    <div className={styles.cell} data-differs={otherHousehold ? "" : undefined}>
      <span>{STATUS_LABELS[entry.status]}</span>
      {entry.pid !== null ? (
        <Link href={href(`/people/${entry.pid}`, scope, { wave })}>Person {entry.pid}</Link>
      ) : null}
      {otherHousehold && entry.hhid !== null ? (
        <Link href={href(`/households/${wave}/${entry.hhid}`, scope)}>Household {entry.hhid}</Link>
      ) : null}
    </div>
  );
}

// "Parents and partner" (docs/design/phase6.md §12.1): the person's mother,
// father and partner in each wave, with the relative's household and the
// outline marking a relative who lives in a household other than the person's.
// `scope` is the URL's cohort scope, which the links carry.
export function FamilyElsewhere({
  relatives,
  scope,
}: {
  relatives: Relatives;
  scope: URLSearchParams;
}) {
  const recorded = new Map(relatives.waves.map((entry) => [entry.wave, entry]));
  const rows: WaveGridRow[] = RELATIONS.map((relation) => ({
    key: relation,
    label: ROW_LABELS[relation],
    cells: Object.fromEntries(
      WAVES.map((w) => [
        w,
        cell(recorded.get(w)?.relatives.find((entry) => entry.relation === relation), w, scope),
      ]),
    ) as Record<Wave, ReactNode>,
  }));
  return (
    <Panel title="Parents and partner">
      <div className={styles.body}>
        <WaveGrid
          rows={rows}
          heads={Object.fromEntries(WAVES.map((w) => [w, `W${w}`])) as Record<Wave, ReactNode>}
          gaps={Object.fromEntries(
            WAVES.filter((w) => !recorded.has(w)).map((w) => [w, NO_RECORD]),
          )}
        />
        <p className={styles.legend}>
          <span className={styles.outline} aria-hidden="true" />
          Outlined: the relative lives in a household other than the person’s.
        </p>
      </div>
    </Panel>
  );
}
