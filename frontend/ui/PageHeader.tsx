import type { ReactNode } from "react";
import { Breadcrumbs, type Crumb } from "./Breadcrumbs";
import styles from "./PageHeader.module.css";

// Every route opens with this: breadcrumb, h1, one-line description, actions on
// the right, then an optional toolbar row (wave switcher, view toggles).
export function PageHeader({
  title,
  description,
  breadcrumbs,
  actions,
  toolbar,
}: {
  title: ReactNode;
  description?: ReactNode;
  breadcrumbs?: Crumb[];
  actions?: ReactNode;
  toolbar?: ReactNode;
}) {
  return (
    <header className={styles.header}>
      {breadcrumbs?.length ? <Breadcrumbs items={breadcrumbs} /> : null}
      <div className={styles.titleRow}>
        <div className={styles.text}>
          <h1 className={styles.title}>{title}</h1>
          {description ? (
            <p className={styles.description}>{description}</p>
          ) : null}
        </div>
        {actions ? <div className={styles.actions}>{actions}</div> : null}
      </div>
      {toolbar ? <div className={styles.toolbar}>{toolbar}</div> : null}
    </header>
  );
}
