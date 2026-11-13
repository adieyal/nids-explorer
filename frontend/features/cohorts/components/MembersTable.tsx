import Link from "next/link";
import { withScope } from "@/lib/scope";
import { Panel, formatMoney, formatNumber } from "@/ui";
import type { Members } from "../api";
import styles from "./Cohorts.module.css";

const LABELS: Record<string, string> = {
  pid: "Person",
  age: "Age",
  gender: "Gender",
  education: "Education",
  employment: "Employment",
  hhid: "Household",
  outcome: "Outcome",
  household_size: "Household size",
  household_income: "Household income",
};
const NUMERIC = new Set(["age", "household_size", "household_income"]);

// One page of a cohort's members from `/members` (positional rows in
// `columns` order). Person and household links keep the cohort in scope;
// `pageHref` builds the links to other pages.
export function MembersTable({
  members,
  cohort,
  pageHref,
}: {
  members: Members;
  cohort: string;
  pageHref: (page: number) => string;
}) {
  const { columns, rows, wave } = members,
    scope = withScope(new URLSearchParams({ wave: String(wave) }), { cohort, vs: null }),
    cell = (row: Members["rows"][number], name: string) => row[columns.indexOf(name)] ?? null;
  const show = (name: string, value: string | number | null) => {
    if (value === null) return "–";
    if (name === "pid") return <Link href={`/people/${value}?${scope}`}>{value}</Link>;
    if (name === "hhid")
      return <Link href={`/households/${wave}/${value}?${withScope(new URLSearchParams(), { cohort, vs: null })}`}>{value}</Link>;
    if (name === "household_income" && typeof value === "number") return formatMoney(value);
    return typeof value === "number" ? formatNumber(value) : value;
  };
  return (
    <Panel title="Members" as="section">
      <p className={styles.hint}>
        {formatNumber(members.total)} people with a record in wave {wave}
        {members.without_record
          ? `; ${formatNumber(members.without_record)} more members have no record in wave ${wave} and are not listed`
          : ""}
        .
      </p>
      {rows.length ? (
        <div className={styles.scroll}>
          <table className={styles.table}>
            <caption className={styles.hidden}>Members in wave {wave}</caption>
            <thead>
              <tr>
                {columns.map((name) => (
                  <th key={name} scope="col" className={NUMERIC.has(name) ? styles.number : undefined}>
                    {LABELS[name] ?? name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row, index) => (
                <tr key={String(cell(row, "pid") ?? index)}>
                  {columns.map((name) => (
                    <td key={name} className={NUMERIC.has(name) ? styles.number : undefined}>
                      {show(name, cell(row, name))}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      {members.pages > 1 && (
        <nav className={styles.pages} aria-label="Member pages">
          <span>
            Page {members.page} of {formatNumber(members.pages)}
          </span>
          {members.page > 1 && <Link href={pageHref(members.page - 1)}>Previous</Link>}
          {members.page < members.pages && <Link href={pageHref(members.page + 1)}>Next</Link>}
        </nav>
      )}
    </Panel>
  );
}
