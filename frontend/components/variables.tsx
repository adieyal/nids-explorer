"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Fragment, useState } from "react";
import { DEFAULT_CHARTS, withCharts } from "@/features/charts";
import { automaticKey, ConceptDistribution } from "@/features/concepts";
import { AddToDomain } from "@/features/domains";
import { addFilterQuery } from "@/features/filters";
import { href, type View } from "@/lib/api";
import { scopeQuery } from "@/lib/scope";
import { Button, EmptyState, PageHeader, Select, WAVES, type Wave } from "@/ui";
import { WaveRuler } from "@/ui/charts";
import { formatNumber } from "@/ui/format";
import { Pagination, QueryForm, SearchInput } from "./ui";
import styles from "./variables.module.css";

type Variable = View<"variables">["data"]["records"][number];

// One consolidated column and its definition in each wave it appears in.
export type VariableColumn = {
  key: string;
  module: string;
  name: string;
  records: Variable[];
};

const EXAMPLES = ["income", "school", "mother", "grant", "marital"];

// The variable guide. `columns` is null before any search (or module) is
// chosen; `truncated` is the number of definitions read when there were more
// than the route fetches.
export default function Variables({
  view,
  columns,
  columnCount = 0,
  page,
  pages,
  truncated,
  definitions = 0,
}: {
  view: View<"variables">;
  columns: VariableColumn[] | null;
  columnCount?: number;
  page: number;
  pages: number;
  truncated: number | false;
  definitions?: number;
}) {
  const { data, meta } = view,
    waveFiltered = data.catalog_wave !== "all",
    scope = scopeQuery(useSearchParams());
  return (
    <>
      <PageHeader
        title="Variables"
        description="Search original variable names, definitions and category labels. A similar name does not guarantee the same question in every wave: read the source definitions before comparing."
        toolbar={
          <QueryForm
            className={styles.search}
            values={{
              q: data.search,
              catalog_wave: data.catalog_wave,
              module: data.selected_module,
              page: null,
            }}
          >
            <label className={styles.query}>
              <span>Search names and definitions</span>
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
              <span>Wave</span>
              <Select name="catalog_wave" defaultValue={data.catalog_wave}>
                <option value="all">All waves</option>
                {WAVES.map((wave) => (
                  <option key={wave} value={wave}>
                    Wave {wave}
                  </option>
                ))}
              </Select>
            </label>
            <label>
              <span>Module</span>
              <Select name="module" defaultValue={data.selected_module}>
                <option value="all">All modules</option>
                {Object.entries(meta.modules).map(([module, label]) => (
                  <option key={module} value={module}>
                    {label}
                  </option>
                ))}
              </Select>
            </label>
          </QueryForm>
        }
      />
      {columns === null ? (
        <EmptyState
          title="Search the variable guide"
          body="Type a word from a question, a variable name or a category label. Results list one row per column, with the waves it was asked in."
          action={
            <ul className={styles.examples} aria-label="Example searches">
              {EXAMPLES.map((example) => (
                <li key={example}>
                  <Link href={href("/variables", scope, { q: example })}>
                    {example}
                  </Link>
                </li>
              ))}
            </ul>
          }
        />
      ) : (
        <Results
          columns={columns}
          columnCount={columnCount}
          modules={meta.modules}
          summary={
            `${formatNumber(columnCount)} columns · ${formatNumber(definitions)} definitions` +
            (waveFiltered ? ` in wave ${data.catalog_wave}` : "")
          }
          truncated={truncated}
          definitions={definitions}
          page={page}
          pages={pages}
        />
      )}
    </>
  );
}

function Results({
  columns,
  columnCount,
  modules,
  summary,
  truncated,
  definitions,
  page,
  pages,
}: {
  columns: VariableColumn[];
  columnCount: number;
  modules: Record<string, string>;
  summary: string;
  truncated: number | false;
  definitions: number;
  page: number;
  pages: number;
}) {
  const [open, setOpen] = useState<string | null>(null);
  if (!columns.length)
    return (
      <EmptyState
        title="No definitions match"
        body="Try a shorter phrase, another spelling, or all waves and modules."
      />
    );
  return (
    <section aria-labelledby="variables-results">
      <h2 id="variables-results" className={styles.summary}>
        {summary}
      </h2>
      {truncated !== false && (
        <p className={styles.note}>
          Showing the columns of the first {formatNumber(truncated)} of{" "}
          {formatNumber(definitions)} matching definitions. Narrow the search
          or choose a module to see the rest.
        </p>
      )}
      <table className={styles.table} aria-label="Matching variables">
        <thead>
          <tr>
            <th scope="col">Column</th>
            <th scope="col">Description</th>
            <th scope="col">Waves</th>
            <th scope="col">
              <span className="sr-only">Details</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {columns.map((column) => {
            const latest = column.records[column.records.length - 1],
              expanded = open === column.key,
              detailsId = `variable-${column.key}`,
              present = Object.fromEntries(
                WAVES.map((wave) => [
                  wave,
                  column.records.some((record) => record.wave === wave),
                ]),
              ) as Record<Wave, boolean>;
            return (
              <Fragment key={column.key}>
                <tr className={styles.row}>
                  <th scope="row" data-label="Column">
                    <code>{column.name}</code>
                    <span className={styles.module}>
                      {modules[column.module] ?? column.module}
                    </span>
                  </th>
                  <td data-label="Description">
                    {latest?.label || "No description in source metadata"}
                  </td>
                  <td data-label="Waves">
                    <WaveRuler present={present} />
                  </td>
                  <td className={styles.toggle}>
                    <Button
                      size="sm"
                      variant="ghost"
                      aria-expanded={expanded}
                      aria-controls={detailsId}
                      onClick={() => setOpen(expanded ? null : column.key)}
                    >
                      {expanded ? "Hide" : "Details"}
                    </Button>
                  </td>
                </tr>
                {expanded && (
                  <tr id={detailsId} className={styles.detailsRow}>
                    <td colSpan={4}>
                      <ColumnDetails column={column} />
                    </td>
                  </tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
      <Pagination page={page} pages={pages} total={columnCount} />
    </section>
  );
}

// A column's sources and codes per wave, and the concept tools for it.
function ColumnDetails({ column }: { column: VariableColumn }) {
  const scope = scopeQuery(useSearchParams());
  const first = column.records[0],
    key = first ? automaticKey(column.module, column.name) : null;
  return (
    <div className={styles.details}>
      <div className={styles.sources}>
        {column.records.map((record) => (
          <div key={record.wave} className={styles.source}>
            <h3>
              Wave {record.wave} · <code>{record.source_name}</code>
            </h3>
            {record.label && <p>{record.label}</p>}
            <p className={styles.path}>{record.source}</p>
            {Object.keys(record.codes).length ? (
              <dl className={styles.codes}>
                {Object.entries(record.codes).map(([code, label]) => (
                  <div key={code}>
                    <dt>{code}</dt>
                    <dd>{label}</dd>
                  </div>
                ))}
              </dl>
            ) : (
              <p className={styles.path}>No category labels supplied.</p>
            )}
          </div>
        ))}
      </div>
      {key && first && (
        <div className={styles.concept}>
          <div className={styles.actions}>
            <Button
              size="sm"
              // The overview opens at this variable's latest wave.
              href={href("/", addFilterQuery(key, scope), {
                wave: column.records[column.records.length - 1]?.wave ?? first.wave,
              })}
            >
              Filter by
            </Button>
            <Button
              size="sm"
              href={href(
                "/",
                withCharts(scope, [...DEFAULT_CHARTS, `${key}:waves`]),
              )}
            >
              Chart across waves
            </Button>
            <AddToDomain conceptKey={key} size="sm" />
          </div>
          <ConceptDistribution conceptKey={key} />
        </div>
      )}
    </div>
  );
}
