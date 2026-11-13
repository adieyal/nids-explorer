import type { ReactNode } from "react";
import styles from "./Disclosure.module.css";

// A styled <details>: secondary content such as "Show table" or source fields.
export function Disclosure({
  summary,
  defaultOpen = false,
  children,
}: {
  summary: ReactNode;
  defaultOpen?: boolean;
  children?: ReactNode;
}) {
  return (
    <details className={styles.disclosure} open={defaultOpen || undefined}>
      <summary className={styles.summary}>{summary}</summary>
      <div className={styles.body}>{children}</div>
    </details>
  );
}
