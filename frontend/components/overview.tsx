"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  ADD_FILTER,
  FilterChips,
  selectionQuery,
  withFilters,
  type FilterConcept,
} from "@/features/filters";
import { ShellSidebar } from "@/features/shell";
import { href, type View } from "@/lib/api";
import { ExplorerPage, type ViewStatus } from "./explorer";
import styles from "./overview.module.css";
import {
  number,
  Pagination,
  QueryForm,
  QueryLink,
  SaveCohort,
  Stats,
} from "./ui";
// The overview route's client part: loads the view for the URL and renders it.
// `concepts` come from the server-side catalogue, for the filter chips.
export function OverviewView({ concepts }: { concepts: FilterConcept[] }) {
  return (
    // `add=` only opens the filter editor; it does not change the selection.
    <ExplorerPage page="overview" localParams={[ADD_FILTER]}>
      {(view, refresh, status) => (
        <Overview
          view={view}
          onSaved={refresh}
          status={status}
          concepts={concepts}
        />
      )}
    </ExplorerPage>
  );
}
function Overview({
  view,
  onSaved,
  status,
  concepts,
}: {
  view: View<"overview">;
  onSaved: () => void;
  status: ViewStatus;
  concepts: FilterConcept[];
}) {
  const search = useSearchParams(),
    { data, meta } = view,
    { filters, summary } = data,
    params = selectionQuery(filters.wave, search);
  return (
    <>
      <div className={styles.titleRow}>
        <h1>People, households, and the years between</h1>
        <Link
          prefetch={false}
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
      <ShellSidebar>
        <section className={styles.filters}>
          <h2>Define your cohort</h2>
          <QueryForm className={styles.form} values={{ wave: filters.wave }}>
            <label>
              Viewed wave
              <select name="wave" defaultValue={filters.wave}>
                {[1, 2, 3, 4].map((w) => (
                  <option key={w}>{w}</option>
                ))}
              </select>
            </label>
          </QueryForm>
          <FilterChips
            concepts={concepts}
            predicate={data.predicate}
            current={status.current}
            issues={status.issues}
          />
        </section>
      </ShellSidebar>
      <SaveCohort filters={filters} params={params} onSaved={onSaved} />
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
        <Link
          prefetch={false}
          className="button"
          href={href("/cohort", params)}
        >
          Follow this cohort
        </Link>
      </section>
      <div className="chart-grid">
        {summary.charts.map((chart) => (
          <section className="chart-card" key={chart.title}>
            <h2>{chart.title}</h2>
            <p className="muted">
              {number(chart.denominator)} usable records · {chart.unit}
            </p>
            {chart.bars.map((bar, index) => (
              <Link
                prefetch={false}
                className="bar-row"
                key={`${bar.label}-${index}`}
                href={href("/", withFilters(search, bar.filters))}
              >
                <span>{bar.label}</span>
                <span className="bar-track">
                  <i
                    style={{
                      width: `${chart.denominator ? (100 * bar.count) / chart.denominator : 0}%`,
                    }}
                  />
                </span>
                <strong>{number(bar.count)}</strong>
              </Link>
            ))}
            {chart.missing > 0 && (
              <small>{number(chart.missing)} missing or unusable values</small>
            )}
          </section>
        ))}
      </div>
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
