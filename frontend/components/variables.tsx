"use client";
import Link from "next/link";
import { DEFAULT_CHARTS, withCharts } from "@/features/charts";
import { automaticKey, ConceptDistribution } from "@/features/concepts";
import { AddToDomain } from "@/features/domains";
import { addFilterQuery } from "@/features/filters";
import { href, type View } from "@/lib/api";
import { Heading, number, Pagination, QueryForm, SearchInput } from "./ui";
import styles from "./variables.module.css";
export default function Variables({ view }: { view: View<"variables"> }) {
  const { data, meta } = view;
  return (
    <>
      <Heading eyebrow="Read the data in its own terms" title="Variable guide">
        Search original variable names, definitions and category labels.
      </Heading>
      <QueryForm
        values={{
          q: data.search,
          catalog_wave: data.catalog_wave,
          module: data.selected_module,
        }}
      >
        <label>
          Search names and definitions
          <SearchInput
            name="q"
            value={data.search}
            scope="variables"
            module={data.selected_module}
            wave={data.catalog_wave}
            placeholder="Household income, school, mother…"
          />
        </label>
        <label>
          Source wave
          <select name="catalog_wave" defaultValue={data.catalog_wave}>
            <option value="all">All waves</option>
            {[1, 2, 3, 4].map((wave) => (
              <option key={wave} value={wave}>
                Wave {wave}
              </option>
            ))}
          </select>
        </label>
        <label>
          Module
          <select name="module" defaultValue={data.selected_module}>
            <option value="all">All modules</option>
            {Object.entries(meta.modules).map(([module, label]) => (
              <option key={module} value={module}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <button>Search variables</button>
      </QueryForm>
      <p className="context-note">
        Similar names do not guarantee equivalent questions across waves. Read
        the source definitions before comparing.
      </p>
      <h2>{number(data.total)} matching definitions</h2>
      <div className="variable-list">
        {data.records.map((variable) => {
          const key = automaticKey(variable.module, variable.name);
          return (
            <article
              className="variable"
              key={`${variable.wave}-${variable.module}-${variable.name}`}
            >
              <div>
                <span className="eyebrow">
                  Wave {variable.wave} · {variable.module}
                </span>
                <h3>
                  <code>{variable.source_name}</code>
                </h3>
                <p>{variable.label || "No description in source metadata"}</p>
                <small>
                  Consolidated column: <code>{variable.name}</code>
                </small>
              </div>
              <details>
                <summary>Category codes and source</summary>
                <p className="path">{variable.source}</p>
                <dl className="codes">
                  {Object.entries(variable.codes).map(([code, label]) => (
                    <div key={code}>
                      <dt>{code}</dt>
                      <dd>{label}</dd>
                    </div>
                  ))}
                </dl>
                {!Object.keys(variable.codes).length && (
                  <p>No category labels supplied.</p>
                )}
              </details>
              {key && (
                <div className={styles.concept}>
                  <ConceptDistribution conceptKey={key} />
                  <div className={styles.actions}>
                    <Link
                      prefetch={false}
                      className="button secondary"
                      // The overview opens at this variable's wave.
                      href={href("/", addFilterQuery(key), {
                        wave: variable.wave,
                      })}
                    >
                      Filter by
                    </Link>
                    <Link
                      prefetch={false}
                      className="button secondary"
                      href={href(
                        "/",
                        withCharts(new URLSearchParams(), [...DEFAULT_CHARTS, key]),
                        { wave: variable.wave },
                      )}
                    >
                      Chart
                    </Link>
                    <AddToDomain conceptKey={key} />
                  </div>
                </div>
              )}
            </article>
          );
        })}
      </div>
      {!data.records.length && (
        <p className="empty">
          No definitions match. Try a shorter phrase or all waves.
        </p>
      )}
      <Pagination page={data.page} pages={data.pages} total={data.total} />
    </>
  );
}
