import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import { CohortProblem, loadScope } from "@/features/cohorts";
import { attritionHref } from "@/features/attrition";
import { listConcepts } from "@/features/concepts";
import {
  FilterSummary,
  filterConcepts,
  filterLabel,
  selectionQuery,
} from "@/features/filters";
import { FilterSyntaxError, parseFilter } from "@/features/language";
import { EventTable, loadEventCounts } from "@/features/life-events";
import { RailSummary, ShellSidebar } from "@/features/shell";
import {
  INDIVIDUALS_NOTE,
  WeightToggle,
  WeightingNote,
  WeightsProblem,
} from "@/features/weights";
import {
  DEFAULT_CONCEPT,
  IndividualsView,
  PendingLinks,
  SankeyDiagram,
  TrajectoryControls,
  TrajectoryPeople,
  TransitionMatrix,
  conceptTitle,
  exportHref,
  loadPeople,
  loadTrajectory,
  readTrajectoryParams,
  stateViews,
  trajectoryHref,
  type At,
  type LoadedTrajectory,
  type PeoplePage as People,
} from "@/features/trajectories";
import { href, type CohortRef } from "@/lib/api";
import { searchOf, viewError } from "@/lib/page";
import { readCatalogue } from "@/lib/protocol";
import { readScope, scopeQuery, withScope } from "@/lib/scope";
import {
  Button,
  Chip,
  Disclosure,
  EmptyState,
  ErrorState,
  PageHeader,
  Panel,
  Skeleton,
  Tabs,
  WaveSwitcher,
  formatNumber,
  type Wave,
} from "@/ui";
import { formatEstimate } from "@/ui/format";
import styles from "./cohort.module.css";

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export const metadata: Metadata = { title: "Cohort over time · NIDS explorer" };

const VIEW_TABS = [
  ["sankey", "Flows"],
  ["matrix", "Matrix"],
  ["dots", "Individuals"],
] as const;

// Why a part of the page could not be loaded: the API's message and its
// objections to the URL's filters.
type Problem = { message: string; issues: string[]; code: string | null };
const attempt = <T,>(promise: Promise<T>): Promise<T | Problem> =>
  promise.catch((error: unknown) => viewError(error));
const failed = (value: unknown): value is Problem =>
  typeof value === "object" && value !== null && "message" in value && "issues" in value;

// The cohort editor's URL for the baseline: its wave and applied filters.
function saveQuery(wave: number, filters: readonly string[]) {
  const query = new URLSearchParams({ wave: String(wave) });
  for (const text of filters) query.append("f", text);
  return query;
}

// The cohort's life events by wave; they stream in on their own, so the
// trajectory does not wait for them. `selection` is the baseline selection.
async function LifeEvents({ selection }: { selection: URLSearchParams }) {
  const rows = await loadEventCounts(selection).catch(viewError);
  if ("message" in rows)
    return (
      <Panel title="Life events">
        <ErrorState title="Could not load life events" {...rows} />
      </Panel>
    );
  return <EventTable rows={rows} selection={selection} />;
}

// Cohort over time: the baseline cohort followed across the four waves for one
// concept, as Flows (default), a transition Matrix or Individuals. Everything
// is fetched and rendered on the server; every control is a URL change.
export default async function CohortPage({ searchParams }: Props) {
  const search = searchOf(await searchParams),
    params = readTrajectoryParams(search),
    concept = params.t?.concept ?? DEFAULT_CONCEPT;
  // A cohort that does not exist or no longer validates is shown as such,
  // never replaced by the entire dataset (ADR 0009). Trajectories compare.
  const active = await loadScope(readScope(search), { compare: true });
  if (active.problem)
    return (
      <>
        <PageHeader
          breadcrumbs={[
            { label: "Overview", href: href("/", scopeQuery(search)) },
            { label: "Cohort over time" },
          ]}
          title="Cohort over time"
        />
        <CohortProblem problem={active.problem} path="/cohort" search={search} />
      </>
    );
  const [trajectory, people, catalog, concepts, title] = await Promise.all([
    attempt(loadTrajectory(search, params.view, params)),
    params.at.length
      ? attempt(loadPeople(search, { at: params.at, pid: null, page: params.page }))
      : null,
    readCatalogue(),
    listConcepts(),
    conceptTitle(concept),
  ]);
  const labels = catalog.trajectory_states,
    query = search.toString(),
    hrefFor = (at: At[]) => trajectoryHref(search, { at }),
    byKey = new Map(concepts.map((c) => [c.key, c]));
  // Without the trajectory there is no baseline to show or link from.
  if (failed(trajectory))
    return (
      <>
        <PageHeader
          breadcrumbs={[
            { label: "Overview", href: href("/", scopeQuery(search)) },
            { label: "Cohort over time" },
          ]}
          title={active.cohort?.name ?? "Selected people"}
        />
        <Panel>
          {trajectory.code === "weights_unavailable" ? (
            <WeightsProblem message={trajectory.message} path="/cohort" search={search} />
          ) : (
            <ErrorState title="Could not follow this concept" {...trajectory} />
          )}
        </Panel>
      </>
    );
  const data = trajectory.data,
    baseline = data.baseline_wave as Wave,
    // Weighted, `size` is a population estimate; the rail counts sample people.
    weighting = data.weighting ?? null,
    sample = weighting ? weighting.covered + weighting.uncovered : data.size;

  const chips = data.filters.map((text) => {
    try {
      const filter = parseFilter(text);
      return filterLabel(filter, byKey.get(filter.concept));
    } catch (error) {
      if (error instanceof FilterSyntaxError) return text;
      throw error;
    }
  });
  const waveHref = (w: Wave) => {
    const next = new URLSearchParams(search);
    next.set("wave", String(w));
    next.delete("at");
    next.delete("page");
    return `/cohort?${next}`;
  };
  const viewTabs = VIEW_TABS.map(([view, label]) => ({
    label,
    href: trajectoryHref(search, { view }),
    current: params.view === view,
  }));

  return (
    <PendingLinks>
      <ShellSidebar>
        <RailSummary wave={baseline} people={sample} />
        <FilterSummary
          concepts={filterConcepts(concepts)}
          texts={data.filters}
        />
        <Link href={`/?${selectionQuery(baseline, search)}`}>Edit filters on the overview</Link>
      </ShellSidebar>
      <PageHeader
        breadcrumbs={[
          { label: "Overview", href: `/?${selectionQuery(baseline, search)}` },
          { label: "Cohort over time" },
        ]}
        title={active.cohort?.name ?? "Selected people"}
        description={
          <>
            {weighting
              ? `${formatEstimate(data.size)} ${weighting.unit}${data.n === undefined ? "" : ` (n = ${formatNumber(data.n)})`}`
              : `${formatNumber(data.size)} people`}{" "}
            in wave {data.baseline_wave}, followed in all four waves
          </>
        }
        actions={
          data.size > 0 ? (
            <>
              {/* A selection within a cohort is a set intersection, not a
                  rule, so it is saved only over the entire dataset. */}
              {!active.cohort && (
                <Button href={`/cohorts/new?${saveQuery(data.baseline_wave, data.filters)}`}>
                  Save cohort
                </Button>
              )}
              {/* Attrition follows the baseline into a later wave. */}
              {data.baseline_wave < 4 && (
                <Link href={attritionHref(selectionQuery(baseline, search))}>
                  Who drops out →
                </Link>
              )}
              <a className={styles.export} href={exportHref(search)} download>
                Export history (CSV)
              </a>
            </>
          ) : undefined
        }
        toolbar={
          <div className={styles.toolbar}>
            {active.cohort ? (
              <span className={styles.fixed}>Baseline wave {baseline}</span>
            ) : (
              <span className={styles.group}>
                <span className={styles.label}>Baseline</span>
                <WaveSwitcher wave={baseline} hrefFor={waveHref} />
              </span>
            )}
            <TrajectoryControls
              concepts={filterConcepts(concepts)}
              concept={concept}
              title={title}
              binning={data.binning}
            />
            <WeightToggle panel={baseline === 1 ? "enabled" : "disabled"} />
          </div>
        }
      />
      {chips.length ? (
        <ul className={styles.chips} aria-label="Baseline filters">
          {chips.map((chip) => (
            <li key={chip}>
              <Chip label={chip} />
            </li>
          ))}
        </ul>
      ) : null}
      {data.warnings.length ? (
        <ul className={styles.warnings}>
          {data.warnings.map((warning) => (
            <li key={warning.message}>
              {warning.concept ? `${warning.concept}: ` : ""}
              {warning.message}
            </li>
          ))}
        </ul>
      ) : null}
      {weighting && <WeightingNote weighting={weighting} className={styles.fixed} />}
      {weighting && params.view === "dots" && (
        <p className={styles.fixed}>{INDIVIDUALS_NOTE}</p>
      )}
      <Tabs label="Trajectory view" items={viewTabs} />
      {trajectory.versus ? (
        <Compared
          trajectory={trajectory}
          versus={trajectory.versus}
          labels={labels}
          search={search}
          selected={params.at}
        />
      ) : (
        <Panel>
          {trajectory.data.size === 0 ? (
            <EmptyState
              title="No people match this baseline selection"
              body="Broaden the filters on the overview, or choose another baseline wave."
            />
          ) : (
            <TrajectoryView
              trajectory={trajectory}
              labels={labels}
              search={search}
              query={query}
              hrefFor={hrefFor}
              selected={params.at}
            />
          )}
        </Panel>
      )}
      {people ? (
        failed(people) ? (
          <ErrorState title="Could not list these people" {...people} />
        ) : (
          <SelectedPeople
            people={people}
            labels={labels}
            states={data.states}
            at={params.at}
            search={search}
          />
        )
      ) : null}
      <Suspense
        fallback={
          <Panel title="Life events">
            <Skeleton shape="table" />
          </Panel>
        }
      >
        <LifeEvents selection={selectionQuery(baseline, search)} />
      </Suspense>
      <Disclosure summary="How this cohort is followed">
        <div className={styles.method}>
          <p>
            The baseline fixes a set of people by person ID: everyone with a record in the
            baseline wave who matches the filters. Filters are not reapplied in other waves;
            the same people are followed in all four.
          </p>
          <p>
            In each wave a person is in one state. A wave with no record of them is “No wave
            evidence”; a recorded death takes precedence over everything else; a missing value
            is “Not recorded”. Nothing is carried forward from another wave, and death is never
            inferred from a gap. {weighting
              ? "Counts are weighted estimates for the population, as the note above says."
              : "Counts are unweighted descriptions of the panel, not population estimates."}{" "}
            The CSV export lists every member’s state in every wave.
          </p>
        </div>
      </Disclosure>
    </PendingLinks>
  );
}

// Compared (vs=): side A and side B on one state space, side by side where
// they fit. Selecting people on side B opens that selection with B in scope
// and A compared, since the people list follows the cohort in scope; the view
// controls (basis, wave pair, view) stay on this URL and change both sides.
function Compared({
  trajectory,
  versus,
  labels,
  search,
  selected,
}: {
  trajectory: LoadedTrajectory;
  versus: { a: CohortRef | null; b: CohortRef; data: { size: number } };
  labels: Record<string, string>;
  search: URLSearchParams;
  selected: At[];
}) {
  const scope = readScope(search),
    swapped = withScope(search, { ...scope, cohort: versus.b.id, vs: scope.cohort }),
    weighted = Boolean(trajectory.data.weighting),
    sides = [
      {
        name: versus.a?.name ?? "Entire dataset",
        size: trajectory.data.size,
        search,
        compared: false,
        selected,
      },
      { name: versus.b.name, size: versus.data.size, search: swapped, compared: true, selected: [] },
    ];
  return (
    <div className={styles.sides}>
      {sides.map((side, index) => (
        <Panel key={index}>
          <h2 className={styles.sideName}>
            {side.name}
            <span>{weighted ? formatEstimate(side.size) : formatNumber(side.size)} people</span>
          </h2>
          {side.size === 0 ? (
            <EmptyState
              title="No one on this side matches"
              body="Nobody in this cohort has a record in the baseline wave that matches the filters."
            />
          ) : (
            <TrajectoryView
              trajectory={trajectory}
              compared={side.compared}
              labels={labels}
              search={search}
              query={side.search.toString()}
              hrefFor={(at) => trajectoryHref(side.search, { at })}
              selected={side.selected}
            />
          )}
        </Panel>
      ))}
    </div>
  );
}

// One side of the trajectory in its view: side A's, or side B's when
// `compared`.
function TrajectoryView({
  trajectory,
  compared = false,
  labels,
  search,
  query,
  hrefFor,
  selected,
}: {
  trajectory: LoadedTrajectory;
  compared?: boolean;
  labels: Record<string, string>;
  search: URLSearchParams;
  query: string;
  hrefFor: (at: At[]) => string;
  selected: At[];
}) {
  switch (trajectory.view) {
    case "sankey":
      return (
        <SankeyDiagram
          data={compared && trajectory.versus ? trajectory.versus.data : trajectory.data}
          labels={labels}
          hrefFor={hrefFor}
          selected={selected}
        />
      );
    case "matrix": {
      const params = readTrajectoryParams(search);
      return (
        <TransitionMatrix
          data={compared && trajectory.versus ? trajectory.versus.data : trajectory.data}
          labels={labels}
          basis={params.pct}
          hrefFor={hrefFor}
          basisHref={(pct) => trajectoryHref(search, { pct })}
          pairHref={(from, to) => trajectoryHref(search, { from, to })}
        />
      );
    }
    case "dots": {
      // Individuals are never weighted: `size` is the person count of its paths.
      const side = compared && trajectory.versus ? trajectory.versus.data : trajectory.data,
        data = side.weighting
          ? { ...side, size: side.dots.paths.reduce((sum, path) => sum + path[4], 0) }
          : side;
      return (
        <IndividualsView
          data={data}
          labels={labels}
          query={query}
          hrefFor={hrefFor}
          flowsHref={trajectoryHref(search, { view: "sankey" })}
          matrixHref={trajectoryHref(search, { view: "matrix" })}
        />
      );
    }
  }
}

function SelectedPeople({
  people,
  labels,
  states,
  at,
  search,
}: {
  people: People;
  labels: Record<string, string>;
  states: Parameters<typeof stateViews>[0];
  at: At[];
  search: URLSearchParams;
}) {
  // The person page opens at the last wave of the selection.
  const wave = at[at.length - 1]?.wave ?? 1;
  return (
    <TrajectoryPeople
      people={people}
      views={stateViews(states, labels)}
      at={at}
      personHref={(pid) =>
        href(`/people/${pid}`, withScope(new URLSearchParams({ wave: String(wave) }), readScope(search)))
      }
      pageHref={(page) => trajectoryHref(search, { page })}
      clearHref={trajectoryHref(search, { at: [] })}
    />
  );
}
