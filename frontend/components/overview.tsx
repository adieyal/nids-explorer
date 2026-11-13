"use client";
import Link from "next/link";
import { ShellSidebar } from "@/features/shell";
import { filterQuery, href, type View } from "@/lib/api";
import styles from "./overview.module.css";
import {
  number,
  Pagination,
  QueryForm,
  QueryLink,
  SaveCohort,
  Stats,
} from "./ui";
export default function Overview({
  view,
  onSaved,
}: {
  view: View<"overview">;
  onSaved: () => void;
}) {
  const { data, meta } = view,
    { filters, summary } = data,
    params = filterQuery(filters);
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
          <QueryForm className={styles.form} values={filters}>
            <div className={styles.grid}>
              <label className={styles.wide}>
                Wave
                <select name="wave" defaultValue={filters.wave}>
                  {[1, 2, 3, 4].map((w) => (
                    <option key={w}>{w}</option>
                  ))}
                </select>
              </label>
              {(
                ["age_min", "age_max"] satisfies Array<"age_min" | "age_max">
              ).map((key) => (
                <label key={key}>
                  {key === "age_min" ? "Age from" : "Age to"}
                  <input
                    name={key}
                    type="number"
                    min={0}
                    max={130}
                    defaultValue={filters[key] ?? ""}
                    placeholder="Any"
                  />
                </label>
              ))}
              <label className={styles.wide}>
                Gender
                <select name="gender" defaultValue={filters.gender}>
                  <option value="all">All recorded values</option>
                  <option value="1">Male</option>
                  <option value="2">Female</option>
                  <option value="unknown">Other / missing code</option>
                </select>
              </label>
              <label className={styles.wide}>
                Employment
                <select name="employment" defaultValue={filters.employment}>
                  {[
                    ["all", "All recorded values"],
                    ["0", "Not economically active"],
                    ["1", "Unemployed: discouraged"],
                    ["2", "Unemployed: strict"],
                    ["unemployed", "Unemployed: strict + discouraged"],
                    ["3", "Employed"],
                    ["unknown", "Other / missing code"],
                  ].map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label className={styles.wide}>
                Interview outcome
                <select name="outcome" defaultValue={filters.outcome}>
                  <option value="all">All outcomes</option>
                  {Object.entries(data.outcome_labels).map(([value, label]) => (
                    <option key={value} value={value}>
                      {label}
                    </option>
                  ))}
                  <option value="missing">No recorded individual outcome</option>
                </select>
              </label>
            </div>
            <details className={styles.advanced}>
              <summary>Household size and income filters</summary>
              <div className={styles.grid}>
                {(
                  [
                    { name: "size_min", label: "Residents from", max: 1000 },
                    { name: "size_max", label: "Residents to", max: 1000 },
                    {
                      name: "income_min",
                      label: "Monthly income from R",
                      max: 1000000000,
                    },
                    {
                      name: "income_max",
                      label: "Monthly income below R",
                      max: 1000000000,
                    },
                  ] satisfies {
                    name: "size_min" | "size_max" | "income_min" | "income_max";
                    label: string;
                    max: number;
                  }[]
                ).map(({ name, label, max }) => (
                  <label key={name}>
                    {label}
                    <input
                      name={name}
                      type="number"
                      min={0}
                      max={max}
                      defaultValue={filters[name] ?? ""}
                    />
                  </label>
                ))}
              </div>
              <p>
                Uses the person&apos;s link-file household. Applying these filters
                excludes unusable household values.
              </p>
            </details>
            <Link
              prefetch={false}
              className={styles.clear}
              href={`/?wave=${filters.wave}`}
            >
              Clear filters
            </Link>
          </QueryForm>
        </section>
      </ShellSidebar>
      <SaveCohort filters={filters} onSaved={onSaved} />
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
                href={href("/", params, { ...bar.changes, page: null })}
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
          <button>Sort people</button>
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
