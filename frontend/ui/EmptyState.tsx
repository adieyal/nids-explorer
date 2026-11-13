import type { ReactNode } from "react";
import styles from "./EmptyState.module.css";

// What to do when there is nothing to show yet: a title, one line of direction
// and, optionally, the action that fills it.
export function EmptyState({
  title,
  body,
  action,
}: {
  title: ReactNode;
  body?: ReactNode;
  action?: ReactNode;
}) {
  return (
    <div className={styles.empty}>
      <p className={styles.title}>{title}</p>
      {body ? <div className={styles.body}>{body}</div> : null}
      {action ? <div className={styles.action}>{action}</div> : null}
    </div>
  );
}
