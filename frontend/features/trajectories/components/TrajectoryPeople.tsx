import { formatNumber } from "@/ui";
import type { TrajectoryPeople as People } from "../api";
import type { At } from "../params";
import type { StateView } from "../states";
import styles from "./TrajectoryPeople.module.css";

// One page of the people at a selection (`at`): each person's four-wave path
// and a link to their page. Server-rendered; paging is a link.
export function TrajectoryPeople({
  people,
  views,
  at,
  personHref,
  pageHref,
  clearHref,
}: {
  people: People;
  views: StateView[];
  at: At[];
  personHref: (pid: number) => string;
  pageHref: (page: number) => string;
  clearHref: string;
}) {
  const label = (key: string) => views.find((view) => view.key === key)?.label ?? key,
    first = (people.page - 1) * 40 + 1,
    last = first + people.people.length - 1;
  return (
    <section className={styles.people} aria-labelledby="trajectory-people">
      <div className={styles.head}>
        <h2 id="trajectory-people" className={styles.title}>
          {formatNumber(people.total)} {people.total === 1 ? "person" : "people"}:{" "}
          {at.map((a) => `${label(a.state)} in wave ${a.wave}`).join(", then ")}
        </h2>
        <a href={clearHref} className={styles.clear}>
          Clear selection
        </a>
      </div>
      {people.people.length ? (
        <ol className={styles.list}>
          <li className={styles.columns} aria-hidden="true">
            <span>Person</span>
            {[1, 2, 3, 4].map((w) => (
              <span key={w}>Wave {w}</span>
            ))}
          </li>
          {people.people.map(([pid, path]) => (
            <li key={pid} className={styles.row}>
              <a href={personHref(pid)} className={styles.pid}>
                {pid}
              </a>
              {path.map((state, w) => {
                const view = views[state];
                return (
                  <span
                    key={w}
                    className={styles.state}
                    data-selected={at.some((a) => a.wave === w + 1) ? "" : undefined}
                  >
                    <span
                      className={styles.swatch}
                      data-swatch={typeof view?.swatch === "number" ? "slot" : view?.swatch}
                      style={
                        typeof view?.swatch === "number" ? { background: view.fill } : undefined
                      }
                      aria-hidden="true"
                    />
                    <span className={styles.wave}>W{w + 1} </span>
                    {view?.label ?? state}
                  </span>
                );
              })}
            </li>
          ))}
        </ol>
      ) : (
        <p className={styles.empty}>Nobody in this cohort has this path.</p>
      )}
      {people.pages > 1 ? (
        <nav className={styles.pages} aria-label="People pages">
          {people.page > 1 ? <a href={pageHref(people.page - 1)}>Previous</a> : <span />}
          <span>
            {formatNumber(first)}–{formatNumber(last)} of {formatNumber(people.total)} · page{" "}
            {people.page} of {people.pages}
          </span>
          {people.page < people.pages ? <a href={pageHref(people.page + 1)}>Next</a> : <span />}
        </nav>
      ) : null}
    </section>
  );
}
