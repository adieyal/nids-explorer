import { Breadcrumbs, type Crumb } from "./Breadcrumbs";
import { Button } from "./Button";
import styles from "./ErrorState.module.css";

// A view that failed to load: what went wrong, the backend's issues if any, a
// "Try again" when the caller can retry (retry is a function, so only a client
// parent such as error.tsx can pass it) and the breadcrumb as the way back.
export function ErrorState({
  title,
  message,
  issues,
  retry,
  breadcrumbs,
}: {
  title: string;
  message: string;
  issues?: string[];
  retry?: () => void;
  breadcrumbs?: Crumb[];
}) {
  return (
    <div className={styles.error} role="alert">
      {breadcrumbs?.length ? <Breadcrumbs items={breadcrumbs} /> : null}
      <p className={styles.title}>{title}</p>
      <p className={styles.message}>{message}</p>
      {issues?.length ? (
        <ul className={styles.issues}>
          {issues.map((issue, index) => (
            <li key={index}>{issue}</li>
          ))}
        </ul>
      ) : null}
      {retry ? (
        <div>
          <Button onClick={retry}>Try again</Button>
        </div>
      ) : null}
    </div>
  );
}
