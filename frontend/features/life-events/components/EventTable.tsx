import Link from "next/link";
import { MISSING_REASON_LABELS } from "@/lib/api";
import { Panel, formatNumber, formatPercent } from "@/ui";
import { EVENT_WAVES, type EventCountRow, type EventWave } from "../api";
import styles from "./LifeEvents.module.css";

// "Life events" on the cohort page (docs/design/phase6.md §12.3): the nine
// events by wave 2–4, each cell the people who had the event and their share
// of those observed, linking to the overview with the event added as a filter.
// `selection` is the URL query the links carry: cohort scope, wave and filters.
export function EventTable({
  rows,
  selection,
}: {
  rows: EventCountRow[];
  selection: URLSearchParams;
}) {
  const overview = (concept: string, wave: EventWave) => {
    const query = new URLSearchParams(selection);
    query.append("f", `${concept}:yes@${wave}`);
    return `/?${query}`;
  };
  return (
    <Panel title="Life events">
      <div className={styles.body}>
        <div className={styles.scroll}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">Event</th>
                {EVENT_WAVES.map((wave) => (
                  <th key={wave} scope="col">
                    W{wave}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.concept}>
                  <th scope="row">{row.title}</th>
                  {EVENT_WAVES.map((wave) => {
                    const cell = row.waves[wave];
                    if (!cell)
                      return (
                        <td key={wave} className={styles.missing}>
                          {MISSING_REASON_LABELS.not_collected}
                        </td>
                      );
                    if (cell.observed === 0)
                      return (
                        <td key={wave} className={styles.missing}>
                          none observed
                        </td>
                      );
                    return (
                      <td key={wave} data-numeric="">
                        <Link href={overview(row.concept, wave)}>
                          {formatNumber(cell.count)} · {formatPercent(cell.count / cell.observed)}
                        </Link>
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className={styles.caption}>
          Share of members observed in both waves. Events compare each wave with the previous one.
        </p>
      </div>
    </Panel>
  );
}
