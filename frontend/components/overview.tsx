import Link from "next/link";
import { Suspense } from "react";
import { ChartGrid, type ChartResult } from "@/features/charts";
import { FilterChips, selectionQuery, type FilterConcept } from "@/features/filters";
import {
  QualitySummary,
  type FlagDefinition,
  type Quality,
} from "@/features/quality";
import { RailSummary, ShellSidebar } from "@/features/shell";
import { ViewMenu, type SavedView } from "@/features/views";
import { WeightToggle, WeightsProblem } from "@/features/weights";
import { href, type Issue, type View } from "@/lib/api";
import { readScope } from "@/lib/scope";
import {
  Button,
  ErrorState,
  PageHeader,
  Select,
  Skeleton,
  WaveSwitcher,
  type Wave,
} from "@/ui";
import { formatNumber } from "@/ui/format";
import styles from "./overview.module.css";
import { Pagination, QueryForm } from "./ui";

// The data-quality counts of the selection, or why they could not be loaded.
export type Checks =
  | { quality: Quality; definitions: FlagDefinition[] }
  | { message: string; issues: string[] };

// The one-line data-quality summary; it streams in on its own, so the rest of
// the overview does not wait for it.
async function DataChecks({
  loading,
  selection,
}: {
  loading: Promise<Checks>;
  selection: URLSearchParams;
}) {
  const checks = await loading;
  if ("message" in checks)
    return <ErrorState title="Could not load the data checks" {...checks} />;
  return <QualitySummary {...checks} selection={selection} />;
}
// The overview, rendered on the server. `search` is the page URL's query,
// `concepts` the curated concepts (for the filter chips) and `charts` the
// server's charts, which stream in after the view, and `views` the saved
// views its menu applies. When the API rejects the
// URL's filters, `problem` replaces the view; the filter chips stay mounted in
// the same place, so an open filter editor survives to correct them.
export function Overview({
  view,
  problem,
  concepts,
  search,
  charts,
  views,
  checks,
}: {
  view: View<"overview"> | null;
  problem: {
    message: string;
    issues: string[];
    code: string | null;
    filterIssues: Issue[];
  } | null;
  concepts: FilterConcept[];
  search: URLSearchParams;
  charts: Promise<Record<string, ChartResult>>;
  views: SavedView[];
  // Started once the view's wave is known; null without a view.
  checks: Promise<Checks> | null;
}) {
  const wave = view?.data.filters.wave ?? Number(search.get("wave") ?? 4);
  return (
    <>
      <ShellSidebar>
        {view && (
          <RailSummary
            wave={wave}
            people={view.data.summary.total}
            households={view.data.summary.households}
          />
        )}
        <section className={styles.filters}>
          <h2>Filters</h2>
          <FilterChips
            concepts={concepts}
            predicate={view?.data.predicate}
            current={view !== null}
            issues={problem?.filterIssues ?? []}
            wave={wave}
          />
        </section>
      </ShellSidebar>
      {view ? (
        <OverviewBody
          view={view}
          concepts={concepts}
          search={search}
          charts={charts}
          views={views}
          checks={checks}
        />
      ) : problem?.code === "weights_unavailable" ? (
        <WeightsProblem message={problem.message} path="/" search={search} />
      ) : (
        <ErrorState
          title="These filters could not be applied"
          message={problem?.message ?? ""}
          issues={problem?.issues}
        />
      )}
    </>
  );
}
function Summary({
  counts,
  label,
}: {
  counts: View<"overview">["data"]["summary"];
  label?: string;
}) {
  return (
    <dl className={styles.summary} aria-label={label}>
      {(
        [
          ["people", counts.total],
          ["interviewed", counts.interviewed],
          ["resident", counts.resident_people],
          ["households", counts.households],
        ] as const
      ).map(([name, value]) => (
        <div key={name}>
          <dt>{name}</dt>
          <dd>{formatNumber(value)}</dd>
        </div>
      ))}
    </dl>
  );
}
function OverviewBody({
  view,
  concepts,
  search,
  charts,
  views,
  checks,
}: {
  view: View<"overview">;
  concepts: FilterConcept[];
  search: URLSearchParams;
  charts: Promise<Record<string, ChartResult>>;
  views: SavedView[];
  checks: Promise<Checks> | null;
}) {
  const { data } = view,
    { filters, summary } = data,
    // A selection within a cohort is a set intersection, not a rule, so only a
    // selection over the entire dataset is saved as a cohort.
    unscoped = !readScope(search).cohort,
    params = selectionQuery(filters.wave, search),
    counts = Object.fromEntries(
      data.coverage.map(([wave, people]) => [wave, people]),
    ) as Record<Wave, number>,
    // A wave link keeps the filters and drops the page number.
    waveHref = (wave: Wave) => {
      const query = new URLSearchParams(search);
      query.set("wave", String(wave));
      query.delete("page");
      return href("/", query);
    };
  return (
    <>
      <PageHeader
        title="Overview"
        description="Who is in the selected population, wave by wave."
        actions={
          <>
            {unscoped && (
              <Button href={`/cohorts/new?${selectionQuery(filters.wave, search)}`}>
                Save cohort
              </Button>
            )}
            <Button variant="primary" href={href("/cohort", params)}>
              Follow over time
            </Button>
          </>
        }
        toolbar={
          <>
            <WaveSwitcher
              wave={filters.wave as Wave}
              hrefFor={waveHref}
              counts={counts}
            />
            <WeightToggle />
            {/* The selection's counts on one line, so charts start high.
                Compared (vs=), one line per side, A first. */}
            {view.compare ? (
              <div className={styles.summaries}>
                {(
                  [
                    [view.compare.a?.name ?? "Entire dataset", summary],
                    [view.compare.b.name, view.compare.b_side.summary],
                  ] as const
                ).map(([name, counts], index) => (
                  // vs= may name the cohort in scope: the names can repeat.
                  <div key={index} className={styles.sideSummary}>
                    <span className={styles.sideName}>{name}</span>
                    <Summary counts={counts} label={name} />
                  </div>
                ))}
              </div>
            ) : (
              <Summary counts={summary} />
            )}
          </>
        }
      />
      {checks ? (
        <Suspense fallback={<Skeleton shape="text" />}>
          <DataChecks loading={checks} selection={params} />
        </Suspense>
      ) : null}
      <ViewMenu views={views} wave={filters.wave} />
      <Suspense fallback={<Skeleton shape="chart" />}>
        <ChartGrid
          concepts={concepts}
          wave={filters.wave}
          filters={data.predicate.filters}
          charts={charts}
        />
      </Suspense>
      <section className={styles.people} aria-labelledby="people-heading">
        <div className={styles.peopleHead}>
          <h2 id="people-heading">People</h2>
          <QueryForm className={styles.sort} values={{ sort: data.sort }}>
            <label htmlFor="sort-people">Sort people</label>
            <Select id="sort-people" name="sort" defaultValue={data.sort}>
              <option value="pid">Person ID, lowest first</option>
              <option value="age">Age, highest first</option>
              <option value="income">Household income, highest first</option>
            </Select>
          </QueryForm>
          {/* A plain link: a Link would prefetch the export. */}
          <a
            className={styles.download}
            href={href("/api/export.csv", params, { sort: data.sort })}
          >
            Download CSV
          </a>
        </div>
        <div className={styles.tableWrap}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">Person ID</th>
                <th scope="col" className={styles.number}>
                  Age
                </th>
                <th scope="col">Gender</th>
                <th scope="col">Employment</th>
                <th scope="col">Interview outcome</th>
                <th scope="col">Household</th>
              </tr>
            </thead>
            {/* Row links stay unprefetched: two per row would each prefetch. */}
            <tbody>
              {data.people.map((person) => (
                <tr key={person.pid}>
                  <td data-label="Person ID">
                    <Link
                      prefetch={false}
                      href={href(`/people/${person.pid}`, params)}
                    >
                      {person.pid}
                    </Link>
                  </td>
                  <td data-label="Age" className={styles.number}>
                    {person.age === null ? "Not recorded" : formatNumber(person.age)}
                  </td>
                  <td data-label="Gender">{person.gender}</td>
                  <td data-label="Employment">{person.employment}</td>
                  <td data-label="Interview outcome">{person.outcome}</td>
                  <td data-label="Household">
                    {person.hhid ? (
                      <Link
                        prefetch={false}
                        href={href(
                          `/households/${filters.wave}/${person.hhid}`,
                          params,
                        )}
                      >
                        {person.hhid}
                      </Link>
                    ) : (
                      "Not linked"
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          {!data.people.length && (
            <p className={styles.empty}>
              No people match these filters. Remove a filter to broaden the
              selection.
            </p>
          )}
        </div>
        <Pagination page={data.page} pages={data.pages} total={summary.total} />
      </section>
    </>
  );
}
