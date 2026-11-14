import Link from "next/link";
import { Button, EmptyState, Panel, formatNumber } from "@/ui";
import { href } from "@/lib/api";
import type { FlagDefinition, FlagPeople as FlagPeopleData } from "../api";
import styles from "./Quality.module.css";

// The people a flag raised, a page at a time, each with the pairs of waves
// that disagree. `selection` is the URL query the links carry: cohort scope,
// wave and filters.
export function FlagPeople({
  definition,
  data,
  selection,
}: {
  definition: FlagDefinition;
  data: FlagPeopleData;
  selection: URLSearchParams;
}) {
  const page = (number: number) =>
    href("/quality", selection, { flag: data.key, page: number });
  return (
    <Panel title={`${definition.title}: people`}>
      {data.total === 0 ? (
        <EmptyState
          title="This check raised no one"
          body="Nobody in this selection has values that disagree. Broaden the selection on the overview."
        />
      ) : (
        <div className={styles.body}>
          <div className={styles.scroll}>
            <table className={styles.table}>
              <thead>
                <tr>
                  <th scope="col">Person ID</th>
                  <th scope="col">Waves that disagree</th>
                </tr>
              </thead>
              <tbody>
                {data.people.map(([pid, pairs]) => (
                  <tr key={pid}>
                    <th scope="row">
                      <Link href={href(`/people/${pid}`, selection)} prefetch={false}>
                        {pid}
                      </Link>
                    </th>
                    <td>{pairs.map(([a, b]) => `W${a} and W${b}`).join(", ")}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <nav className={styles.pagination} aria-label="Pages of flagged people">
            <span>
              Page {data.page} of {formatNumber(data.pages)} · {formatNumber(data.total)} people
            </span>
            <span className={styles.pageLinks}>
              {data.page > 1 ? <Button href={page(data.page - 1)}>Previous</Button> : null}
              {data.page < data.pages ? <Button href={page(data.page + 1)}>Next</Button> : null}
            </span>
          </nav>
        </div>
      )}
    </Panel>
  );
}
