// The legacy components' shared parts that render on the server; the
// interactive ones live in ./controls.
import { formatMoney, number } from "@/ui/format";
import type { ReactNode } from "react";
import { QueryLink } from "./controls";
import styles from "./ui.module.css";
export {
  QueryForm,
  QueryLink,
  SaveCohort,
  SaveCohortButton,
  SearchInput,
  SourceFields,
} from "./controls";
export { number };
export const money = (value: number | null) =>
  value === null ? "Not recorded" : formatMoney(value);
export function Heading({
  eyebrow,
  title,
  children,
  action,
}: {
  eyebrow: string;
  title: string;
  children?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className="page-heading">
      <div>
        <p className="eyebrow">{eyebrow}</p>
        <h1>{title}</h1>
        {children && <p className="lead">{children}</p>}
      </div>
      {action}
    </div>
  );
}
export function Stats({
  items,
}: {
  items: ReadonlyArray<readonly [string, string, string?]>;
}) {
  return (
    <div className="stats">
      {items.map(([label, value, note]) => (
        <div key={label}>
          <span>{label}</span>
          <strong>{value}</strong>
          {note && <small>{note}</small>}
        </div>
      ))}
    </div>
  );
}
export function Pagination({
  page,
  pages,
  total,
}: {
  page: number;
  pages: number;
  total: number;
}) {
  return (
    <nav className={styles.pagination} aria-label="Result pages">
      <span>
        Page {page} of {number(pages)} · {number(total)} records
      </span>
      <span className={styles.pageLinks}>
        {page > 1 && (
          <QueryLink changes={{ page: page - 1 }} className={styles.pageLink}>
            Previous
          </QueryLink>
        )}
        {page < pages && (
          <QueryLink changes={{ page: page + 1 }} className={styles.pageLink}>
            Next
          </QueryLink>
        )}
      </span>
    </nav>
  );
}
