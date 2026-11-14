import Link from "next/link";
import type { ReactNode } from "react";
import type { Concept } from "@/features/concepts";
import { ConceptCard } from "@/features/domains";
import { PersonFlags } from "@/features/quality";
import { href, MISSING_REASON_LABELS, type DomainEntry } from "@/lib/api";
import { Panel, Tabs, WAVES, type Wave } from "@/ui";
import { WaveGrid, type WaveGridGap, type WaveGridRow } from "@/ui/charts";
import { formatConceptNumber, formatMoney } from "@/ui/format";
import type { Timeline, TimelineCell, TimelineStatus } from "../api";
import styles from "./PersonTimeline.module.css";

type Described = Pick<Concept, "title" | "kind" | "unit" | "states">;

const STATUS_LABELS: Record<TimelineStatus, string> = {
  observed: "Observed",
  deceased: "Recorded deceased",
  no_evidence: "No wave evidence",
};
const GAPS: Record<Exclude<TimelineStatus, "observed">, WaveGridGap> = {
  deceased: { label: STATUS_LABELS.deceased, swatch: "deceased" },
  no_evidence: { label: STATUS_LABELS.no_evidence, swatch: "missing" },
};
// "No record" and "not collected" are hatched; a missing code is solid.
const HATCHED = new Set(["no_record", "not_collected"]);

// Links on the timeline land on it, not at the top of the page.
const HASH = "#timeline";

const lowerFirst = (text: string) => text.charAt(0).toLowerCase() + text.slice(1);

function cellText(key: string, concept: Described, cell: TimelineCell): ReactNode {
  if (cell === null) return "No value";
  if (typeof cell === "object")
    return (
      <span className={styles.missing}>
        <i
          className={styles.swatch}
          data-hatched={HATCHED.has(cell.missing) ? "" : undefined}
          aria-hidden="true"
        />
        {MISSING_REASON_LABELS[cell.missing]}
      </span>
    );
  if (typeof cell === "number") {
    if (concept.kind === "category")
      throw new Error(`${key} is a category but its timeline holds a number.`);
    return concept.kind === "money" ? formatMoney(cell) : formatConceptNumber(cell, concept.unit);
  }
  const state = concept.states.find((item) => item.key === cell);
  if (!state) throw new Error(`${key} has no state ${cell}.`);
  return state.label;
}

// The person timeline (ADR 0007): domain tabs choose the rows, waves are the
// columns, and selecting a value (`cell` at `wave`) shows its percentile card
// beside the grid. A wave the person is deceased in, or has no evidence in,
// is one hatched cell. `toolbar` sits under the tabs (the domain's name and
// editor); `note` explains the card's comparison population.
export function PersonTimeline({
  timeline,
  catalogue,
  tabs,
  wave,
  path,
  params,
  householdParams,
  toolbar,
  note,
}: {
  timeline: Timeline;
  catalogue: Concept[];
  tabs: DomainEntry[];
  wave: Wave;
  path: string;
  params: URLSearchParams;
  householdParams: URLSearchParams;
  toolbar?: ReactNode;
  note?: ReactNode;
}) {
  const curated = new Map(catalogue.map((concept) => [concept.key, concept])),
    describe = (key: string): Described => {
      const concept = curated.get(key) ?? timeline.concepts[key];
      if (!concept) throw new Error(`The timeline concept ${key} is not described.`);
      return concept;
    },
    status = (w: Wave) => timeline.waves[w - 1].status,
    cell = params.get("cell"),
    link = (changes: Record<string, string | number | null>) =>
      href(path, params, changes) + HASH,
    // The cells in an offending pair, by concept and wave: what each flag says
    // about them. A flag marks a cell; it never changes the value.
    flagged = new Map<string, Map<number, string[]>>();
  for (const flag of timeline.flags) {
    const waves = flagged.get(flag.concept) ?? new Map<number, string[]>();
    for (const w of new Set(flag.pairs.flat()))
      waves.set(w, [...(waves.get(w) ?? []), lowerFirst(flag.title)]);
    flagged.set(flag.concept, waves);
  }

  const rows: WaveGridRow[] = timeline.rows.map((row) => {
    if (!("cells" in row))
      return {
        key: row.concept,
        label: (
          <>
            <code>{row.concept}</code>
            <span className={styles.removed}>Removed concept</span>
          </>
        ),
        cells: { 1: null, 2: null, 3: null, 4: null },
      };
    const concept = describe(row.concept),
      selected = row.concept === cell;
    const marks = flagged.get(row.concept);
    const values = WAVES.map((w) => {
      const value = row.cells[w - 1];
      return status(w) === "observed" && typeof value === "number" ? value : null;
    });
    return {
      key: row.concept,
      label: (
        <Link
          href={link({ cell: row.concept })}
          aria-current={selected ? "true" : undefined}
          className={styles.rowLink}
        >
          {concept.title}
        </Link>
      ),
      spark:
        concept.kind !== "category" && values.some((v) => v !== null)
          ? values
          : undefined,
      cells: Object.fromEntries(
        WAVES.map((w) => [
          w,
          status(w) === "observed" ? (
            <Link
              href={link({ wave: w, cell: row.concept, roster_hhid: null })}
              aria-current={selected && w === wave ? "true" : undefined}
              className={styles.cellLink}
              data-flagged={marks?.has(w) ? "" : undefined}
            >
              {cellText(row.concept, concept, row.cells[w - 1])}
              {marks?.has(w) ? (
                <span className="sr-only">, flagged: {marks.get(w)?.join(", ")}</span>
              ) : null}
            </Link>
          ) : null,
        ]),
      ) as Record<Wave, ReactNode>,
    };
  });

  const heads = Object.fromEntries(
    timeline.waves.map(({ wave: w, status: s, hhid }) => [
      w,
      <span key={w} className={styles.head}>
        <Link
          href={link({ wave: w, roster_hhid: null })}
          aria-current={w === wave ? "true" : undefined}
        >
          Wave {w}
        </Link>
        <span className={styles.status}>{STATUS_LABELS[s]}</span>
        {s === "observed" && hhid !== null ? (
          <Link
            className={styles.household}
            href={href(`/households/${w}/${hhid}`, householdParams, { wave: w })}
          >
            Household {hhid}
          </Link>
        ) : null}
      </span>,
    ]),
  ) as Record<Wave, ReactNode>;
  const gaps = Object.fromEntries(
    timeline.waves.flatMap(({ wave: w, status: s }) =>
      s === "observed" ? [] : [[w, GAPS[s]]],
    ),
  );

  const removed = timeline.rows.some(
    (row) => row.concept === cell && !("cells" in row),
  );
  return (
    <section id="timeline" className={styles.timeline} aria-label="Person across waves">
      <Tabs
        label="Indicator domains"
        items={tabs.map((tab) => ({
          label: tab.name,
          href: link({ domain: tab.id, cell: null }),
          current: tab.id === timeline.domain,
        }))}
      />
      {toolbar}
      <PersonFlags flags={timeline.flags} describe={describe} />
      <div className={styles.layout}>
        <Panel padding="none" as="div">
          <WaveGrid
            rows={rows}
            current={wave}
            heads={heads}
            gaps={gaps}
            selected={cell ?? undefined}
          />
        </Panel>
        <aside className={styles.detail} aria-label="Selected value">
          {timeline.detail ? (
            <>
              <ConceptCard card={timeline.detail} />
              {note}
            </>
          ) : removed ? (
            <p className={styles.hint}>
              This concept was removed from the catalogue, so it has no values.
              Remove it from the domain in the domain editor.
            </p>
          ) : (
            <p className={styles.hint}>
              Select a value to see where it sits among wave {wave} values.
            </p>
          )}
        </aside>
      </div>
      {timeline.waves.some((item) => item.status === "no_evidence") ? (
        <p className={styles.hint}>
          No wave evidence means no individual, administrative or roster
          record. Absence is not evidence of death, a move or a zero value.
        </p>
      ) : null}
    </section>
  );
}
