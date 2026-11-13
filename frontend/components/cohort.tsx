"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import {
  FilterSummary,
  selectionQuery,
  type FilterConcept,
} from "@/features/filters";
import { RailSummary, ShellSidebar } from "@/features/shell";
import { href, type View } from "@/lib/api";
import {
  Heading,
  number,
  Pagination,
  QueryForm,
  QueryLink,
  SaveCohort,
} from "./ui";
import TrajectoryChart from "./trajectories";
export default function Cohort({
  view,
  concepts,
}: {
  view: View<"cohort">;
  concepts: FilterConcept[];
}) {
  const search = useSearchParams(),
    { data, meta } = view,
    { filters, history, selected } = data,
    params = selectionQuery(filters.wave, search);
  return (
    <>
      <ShellSidebar>
        <RailSummary wave={filters.wave} people={history.size} />
        <FilterSummary concepts={concepts} texts={data.predicate.filters} />
        <Link href={href("/", params)}>Edit filters on the overview</Link>
      </ShellSidebar>
      <div className="breadcrumbs">
        <Link prefetch={false} href={href("/", params)}>
          Edit baseline cohort filters
        </Link>
      </div>
      <Heading
        eyebrow="One group · followed over time"
        title="Follow the same people"
        action={
          <a
            className="button secondary"
            href={href("/api/cohort.csv", params)}
          >
            Export full cohort history
          </a>
        }
      >
        Define the group in wave {filters.wave}. See these same people in all
        four waves, before and after selection.
      </Heading>
      {!meta.active_cohort && (
        <SaveCohort filters={filters} params={params} />
      )}
      <section className="baseline-panel">
        <div>
          <span className="eyebrow">Baseline · wave {filters.wave}</span>
          <strong className="baseline-size">
            {number(history.size)} people
          </strong>
          <div className="baseline-conditions">
            {data.conditions.map((condition) => (
              <span key={condition}>{condition}</span>
            ))}
          </div>
          <p>
            Membership is fixed by person ID. Baseline age, employment and
            income filters are not reapplied in other waves.
          </p>
        </div>
        <QueryForm values={{ wave: filters.wave }}>
          <label>
            Baseline wave
            <select
              name="wave"
              defaultValue={filters.wave}
              disabled={!!meta.active_cohort}
            >
              {[1, 2, 3, 4].map((wave) => (
                <option key={wave}>{wave}</option>
              ))}
            </select>
          </label>
          <button disabled={!!meta.active_cohort}>
            Rebuild baseline cohort
          </button>
        </QueryForm>
      </section>
      {history.size > 0 ? (
        <>
          <TrajectoryChart
            data={data.trajectory_data}
            labels={data.state_labels}
            filters={filters}
            params={params}
            followWave={data.follow_wave}
            selectedState={data.selected_state}
          />
          <details className="cohort-counts">
            <summary>Aggregate counts by wave</summary>
            <div className="cohort-chart">
              {history.snapshots.map((snapshot) => (
                <div className="cohort-wave" key={snapshot.wave}>
                  <QueryLink
                    changes={{
                      follow_wave: snapshot.wave,
                      state: "all",
                      page: null,
                    }}
                  >
                    Wave {snapshot.wave}
                  </QueryLink>
                  <div className="cohort-stack">
                    {snapshot.states
                      .filter((item) => item.count)
                      .map((item) => (
                        <QueryLink
                          key={item.state}
                          className={`state-${item.state}`}
                          style={{ width: `${item.percent}%` }}
                          changes={{
                            follow_wave: snapshot.wave,
                            state: item.state,
                            page: null,
                          }}
                        >
                          <span
                            title={`${data.state_labels[item.state]}: ${number(item.count)} (${item.percent.toFixed(1)}%)`}
                          >
                            {item.percent > 8
                              ? `${item.percent.toFixed(1)}%`
                              : ""}
                          </span>
                        </QueryLink>
                      ))}
                  </div>
                  <span>{number(history.size)}</span>
                </div>
              ))}
            </div>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Wave</th>
                    {data.trajectory_data.states.map((state) => (
                      <th key={state}>{data.state_labels[state]}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {history.snapshots.map((snapshot) => (
                    <tr key={snapshot.wave}>
                      <td>Wave {snapshot.wave}</td>
                      {snapshot.states.map((item) => (
                        <td key={item.state}>{number(item.count)}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
          <section id="follow-up">
            <div className="section-heading">
              <h2>Where are they in wave {data.follow_wave}?</h2>
              <nav className="segmented" aria-label="Follow-up wave">
                {history.snapshots.map((snapshot) => (
                  <QueryLink
                    key={snapshot.wave}
                    changes={{ follow_wave: snapshot.wave, page: null }}
                  >
                    Wave {snapshot.wave}
                  </QueryLink>
                ))}
              </nav>
            </div>
            <div className="follow-up-grid">
              {selected.states.map((item) => (
                <QueryLink
                  key={item.state}
                  className={`follow-up-card state-outline-${item.state} ${data.selected_state === item.state ? "selected" : ""}`}
                  changes={{ state: item.state, page: null }}
                >
                  <span>{data.state_labels[item.state]}</span>
                  <strong>{number(item.count)}</strong>
                  <small>{item.percent.toFixed(1)}% of original cohort</small>
                </QueryLink>
              ))}
            </div>
            <p>
              Unemployment breakdown:{" "}
              <strong>{number(selected.strict_unemployed)} strict</strong> and{" "}
              <strong>{number(selected.discouraged)} discouraged</strong>.
            </p>
            {selected.missing_reasons.length > 0 && (
              <details>
                <summary>
                  Interview outcomes without recorded employment
                </summary>
                <ul>
                  {selected.missing_reasons.map((reason) => (
                    <li key={reason.label}>
                      {reason.label}: {number(reason.count)}
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </section>
          <section id="cohort-people">
            <h2>
              {data.selected_state
                ? data.state_labels[data.selected_state]
                : "All original cohort members"}
            </h2>
            <QueryForm values={{ state: data.selected_state ?? "all" }}>
              <label>
                Follow-up employment group
                <select
                  name="state"
                  defaultValue={data.selected_state ?? "all"}
                >
                  <option value="all">All original cohort members</option>
                  {data.trajectory_data.states.map((state) => (
                    <option key={state} value={state}>
                      {data.state_labels[state]}
                    </option>
                  ))}
                </select>
              </label>
              <button>Show people</button>
            </QueryForm>
            <div className="table-wrap">
              <table>
                <thead>
                  <tr>
                    <th>Person ID</th>
                    <th>Age</th>
                    <th>Employment group</th>
                    <th>Source employment response</th>
                    <th>Interview outcome</th>
                  </tr>
                </thead>
                <tbody>
                  {data.records.map((record) => (
                    <tr key={record.pid}>
                      <td>
                        <Link
                          prefetch={false}
                          href={href(`/people/${record.pid}`, params, {
                            wave: data.follow_wave,
                            cohort_wave: filters.wave,
                            cohort_follow: data.follow_wave,
                            cohort_state: data.selected_state ?? "all",
                          })}
                        >
                          {record.pid} ↗
                        </Link>
                      </td>
                      <td>{number(record.age)}</td>
                      <td>{data.state_labels[record.state]}</td>
                      <td>{record.employment_label}</td>
                      <td>{record.outcome}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              page={data.page}
              pages={data.pages}
              total={data.record_count}
            />
          </section>
        </>
      ) : (
        <p className="empty">
          No people match the baseline selection. Broaden the filters.
        </p>
      )}
      <details className="cohort-method">
        <summary>How this cohort is followed</summary>
        <p>
          The baseline selects a fixed set of PIDs. Each has an observation slot
          in all four waves. Employment 3 is employed; 2 strict unemployment; 1
          discouraged; 0 not economically active. Recorded deceased takes
          precedence over employment.
        </p>
        <p>
          A missing person-wave row is no wave evidence. Missing employment is
          not carried forward and death is never inferred from a gap. These are
          unweighted descriptions of the downloaded panel, not population
          estimates. The CSV exports the entire original cohort and every wave.
        </p>
      </details>
    </>
  );
}
