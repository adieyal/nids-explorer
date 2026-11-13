import Link from "next/link";
import { Suspense } from "react";
import { ChartGrid, type ChartResult } from "@/features/charts";
import { FilterChips, selectionQuery, type FilterConcept } from "@/features/filters";
import { RailSummary, ShellSidebar } from "@/features/shell";
import { href, type Issue, type View } from "@/lib/api";
import { ErrorState, Skeleton } from "@/ui";
import styles from "./overview.module.css";
import {
  number,
  Pagination,
  QueryForm,
  QueryLink,
  SaveCohort,
  Stats,
} from "./ui";
// The overview, rendered on the server. `search` is the page URL's query,
// `concepts` the curated concepts (for the filter chips) and `charts` the
// server's charts, which stream in after the view. When the API rejects the
// URL's filters, `problem` replaces the view; the filter chips stay mounted in
// the same place, so an open filter editor survives to correct them.
export function Overview({
  view,
  problem,
  concepts,
  search,
  charts,
}: {
  view: View<"overview"> | null;
  problem: { message: string; issues: string[]; filterIssues: Issue[] } | null;
  concepts: FilterConcept[];
  search: URLSearchParams;
  charts: Promise<Record<string, ChartResult>>;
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
          <QueryForm className={styles.form} values={{ wave }}>
            <label>
              Viewed wave
              <select name="wave" defaultValue={wave}>
                {[1, 2, 3, 4].map((w) => (
                  <option key={w}>{w}</option>
                ))}
              </select>
            </label>
          </QueryForm>
          <FilterChips
            concepts={concepts}
            predicate={view?.data.predicate}
            current={view !== null}
            issues={problem?.filterIssues ?? []}
          />
        </section>
      </ShellSidebar>
      {view ? (
        <OverviewBody
          view={view}
          concepts={concepts}
          search={search}
          charts={charts}
        />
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
function OverviewBody({
  view,
  concepts,
  search,
  charts,
}: {
  view: View<"overview">;
  concepts: FilterConcept[];
  search: URLSearchParams;
  charts: Promise<Record<string, ChartResult>>;
}) {
  const { data, meta } = view,
    { filters, summary } = data,
    params = selectionQuery(filters.wave, search);
  return (
    <>
      <div className={styles.titleRow}>
        <h1>People, households, and the years between</h1>
        <Link
          className="button secondary"
          href={href("/people/314585", params)}
        >
          Explore an example ↗
        </Link>
      </div>
      <div className="coverage">
        <div className="coverage-label">
          <strong>Four waves</strong>
          <small>Full sample coverage</small>
        </div>
        {data.coverage.map(([wave, people, interviews]) => (
          <QueryLink
            key={wave}
            changes={{ wave, page: null }}
            className={`coverage-wave ${wave === filters.wave ? "selected" : ""}`}
          >
            <span>Wave {wave}</span>
            <strong>{number(people)}</strong>
            <small>{number(interviews)} interviewed</small>
          </QueryLink>
        ))}
      </div>
      <SaveCohort filters={filters} params={params} />
      <Stats
        items={[
          ["Selected people", number(summary.total)],
          ["Interview completed", number(summary.interviewed)],
          ["Resident people", number(summary.resident_people)],
          ["Linked households", number(summary.households)],
        ]}
      />
      <section className="cohort-callout">
        <div>
          <h2>Follow these same people over time</h2>
          <p>
            Keep the {number(summary.total)} people selected in wave{" "}
            {filters.wave} and see them in all four waves.
          </p>
        </div>
        <Link className="button" href={href("/cohort", params)}>
          Follow this cohort
        </Link>
      </section>
      <Suspense fallback={<Skeleton shape="chart" />}>
        <ChartGrid
          concepts={concepts}
          wave={filters.wave}
          filters={data.predicate.filters}
          charts={charts}
        />
      </Suspense>
      <section>
        <div className="section-heading">
          <h2>People in this cohort</h2>
          <a
            className="button secondary"
            href={href("/api/export.csv", params, { sort: data.sort })}
          >
            Download filtered CSV
          </a>
        </div>
        <QueryForm values={{ sort: data.sort }}>
          <label>
            Sort people
            <select name="sort" defaultValue={data.sort}>
              <option value="pid">Person ID: lowest first</option>
              <option value="age">Age: highest first</option>
              <option value="income">Household income: highest first</option>
            </select>
          </label>
        </QueryForm>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Person ID</th>
                <th>Age</th>
                <th>Gender</th>
                <th>Employment</th>
                <th>Interview outcome</th>
                <th>Household</th>
              </tr>
            </thead>
            {/* Row links stay unprefetched: two per row would each prefetch. */}
            <tbody>
              {data.people.map((person) => (
                <tr key={person.pid}>
                  <td>
                    <Link
                      prefetch={false}
                      className="record-link"
                      href={href(`/people/${person.pid}`, params)}
                    >
                      {person.pid} ↗
                    </Link>
                  </td>
                  <td>{number(person.age)}</td>
                  <td>{person.gender}</td>
                  <td>{person.employment}</td>
                  <td>{person.outcome}</td>
                  <td>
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
            <p className="empty">
              No people match these filters. Broaden the selection.
            </p>
          )}
        </div>
        <Pagination page={data.page} pages={data.pages} total={summary.total} />
      </section>
      {meta.active_cohort && (
        <p className="context-note">
          This selection is within saved cohort {meta.active_cohort.name}.
        </p>
      )}
    </>
  );
}
