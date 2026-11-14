"use client";
import { useState } from "react";
import { utf16Offset } from "@/features/language";
import { Button, formatNumber } from "@/ui";
import { checkRule, type Diagnostic, type RuleCheck } from "../api";
import styles from "./Rules.module.css";

// The answer to a rule check (docs/design/phase5.md §9.2): how many of the
// wave's people match, how long it took, the warnings and errors with their
// line and column, and the SQL, fetched when its disclosure opens.
export function RuleCheckPanel({
  result,
  text,
  wave,
  cohort,
}: {
  result: RuleCheck;
  text: string;
  wave: number;
  cohort: string | null;
}) {
  return (
    <section className={styles.check} aria-label="Rule check" aria-live="polite">
      {result.count !== null && result.population !== null && (
        <p className={styles.count}>
          {formatNumber(result.count)} of {formatNumber(result.population)} people in wave {wave}
          {cohort ? " of the cohort" : ""}
        </p>
      )}
      {result.elapsed_ms !== null && (
        <p className={styles.hint}>Checked in {formatNumber(result.elapsed_ms)} ms</p>
      )}
      <Diagnostics title="Errors" items={result.errors} text={text} tone="error" />
      <Diagnostics title="Warnings" items={result.warnings} text={text} tone="warning" />
      {result.ok && <Sql key={`${wave} ${cohort} ${text}`} text={text} wave={wave} cohort={cohort} />}
    </section>
  );
}

function Diagnostics({
  title,
  items,
  text,
  tone,
}: {
  title: string;
  items: Diagnostic[];
  text: string;
  tone: "error" | "warning";
}) {
  if (!items.length) return null;
  return (
    <div className={tone === "error" ? styles.errors : styles.warnings}>
      <h3>{title}</h3>
      <ul>
        {items.map((item, index) => (
          <li key={index}>
            {item.start !== null && <span className={styles.place}>{lineColumn(text, item.start)}</span>}
            {item.message}
          </li>
        ))}
      </ul>
    </div>
  );
}

// "line:column" of a code point offset, both counted from 1.
export function lineColumn(text: string, codePoint: number): string {
  const before = text.slice(0, utf16Offset(text, codePoint)),
    lines = before.split("\n");
  return `${lines.length}:${[...lines[lines.length - 1]].length + 1}`;
}

// The rule as SQL: opening the disclosure checks the rule again with
// `sql: true`.
function Sql({ text, wave, cohort }: { text: string; wave: number; cohort: string | null }) {
  const [sql, setSql] = useState<
    { status: "idle" | "loading" } | { status: "done"; sql: string | null } | { status: "failed"; message: string }
  >({ status: "idle" });
  function load(open: boolean) {
    if (!open || sql.status !== "idle") return;
    setSql({ status: "loading" });
    checkRule({ text, wave, cohort, count: false, sql: true }).then(
      (result) => setSql({ status: "done", sql: result.sql }),
      (error: unknown) =>
        setSql({ status: "failed", message: error instanceof Error ? error.message : String(error) }),
    );
  }
  return (
    <details className={styles.sql} onToggle={(event) => load(event.currentTarget.open)}>
      <summary>SQL</summary>
      {sql.status === "loading" && <p className={styles.hint}>Loading the SQL…</p>}
      {sql.status === "failed" && (
        <p className={styles.problem} role="alert">
          The SQL could not be loaded: {sql.message}
        </p>
      )}
      {sql.status === "done" &&
        (sql.sql === null ? (
          <p className={styles.problem}>The API answered without SQL.</p>
        ) : (
          <>
            <pre>{sql.sql}</pre>
            <Button size="sm" onClick={() => navigator.clipboard.writeText(sql.sql!)}>
              Copy
            </Button>
          </>
        ))}
    </details>
  );
}
