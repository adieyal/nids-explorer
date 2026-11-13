import { useId, type ReactNode } from "react";
import styles from "./Panel.module.css";

// A boxed group. Use it for charts and editors only; elsewhere sections are
// separated by rules, not boxes.
export function Panel({
  title,
  actions,
  padding = "md",
  as: Tag = "section",
  children,
}: {
  title?: ReactNode;
  actions?: ReactNode;
  padding?: "none" | "md";
  as?: "section" | "div";
  children?: ReactNode;
}) {
  const titleId = useId();
  const hasHead = Boolean(title || actions);
  return (
    <Tag
      className={`${styles.panel} ${styles[padding]}`}
      aria-labelledby={title && Tag === "section" ? titleId : undefined}
    >
      {hasHead ? (
        <div className={styles.head}>
          {title ? (
            <h2 id={titleId} className={styles.title}>
              {title}
            </h2>
          ) : null}
          {actions ? <div className={styles.actions}>{actions}</div> : null}
        </div>
      ) : null}
      {children}
    </Tag>
  );
}
