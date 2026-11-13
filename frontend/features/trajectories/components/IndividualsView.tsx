import { Button, Disclosure, EmptyState, formatNumber, formatPercent } from "@/ui";
import { Legend } from "@/ui/charts";
import type { DotsTrajectory } from "../api";
import { DOT_CAP } from "../dots";
import type { At } from "../params";
import { occupied, stateViews, type SpecialLabels } from "../states";
import { DotDiagram } from "./DotDiagram";
import styles from "./DotDiagram.module.css";
import tables from "./Tables.module.css";

// Path groups listed in the table view.
const TABLE_PATHS = 50;

// The Individuals view: the dot diagram up to DOT_CAP people, with its path
// groups as a table. Above the cap it says why and offers the other views.
export function IndividualsView({
  data,
  labels,
  query,
  hrefFor,
  flowsHref,
  matrixHref,
}: {
  data: DotsTrajectory;
  labels: SpecialLabels;
  query: string;
  hrefFor: (at: At[]) => string;
  flowsHref: string;
  matrixHref: string;
}) {
  if (data.size > DOT_CAP)
    return (
      <EmptyState
        title={`${formatNumber(data.size)} people are too many to draw one dot each`}
        body={`Individuals shows up to ${formatNumber(DOT_CAP)} people, so that every dot stays at least 3 px wide. Flows and Matrix show the same movements for any number of people; narrow the cohort with filters to see individuals.`}
        action={
          <span className={styles.actions}>
            <Button href={flowsHref} variant="primary" size="sm">
              Show flows
            </Button>
            <Button href={matrixHref} size="sm">
              Show matrix
            </Button>
          </span>
        }
      />
    );
  const views = stateViews(data.states, labels),
    shown = occupied(data.waves, views.length),
    paths = data.dots.paths,
    pathLabel = (path: readonly number[]) =>
      path.map((s) => views[s]?.label ?? s).join(" → ");
  return (
    <figure className={styles.figure}>
      <Legend items={shown.map((i) => ({ label: views[i].label, slot: views[i].swatch }))} />
      <DotDiagram
        states={views}
        paths={paths}
        baseline={data.baseline_wave}
        query={query}
      />
      <Disclosure summary="Show table">
        <div className={tables.scroll}>
          <table className={tables.table}>
            <caption>
              {paths.length > TABLE_PATHS
                ? `The ${TABLE_PATHS} largest of ${formatNumber(paths.length)} path groups`
                : `All ${formatNumber(paths.length)} path groups`}
            </caption>
            <thead>
              <tr>
                <th scope="col">Path, waves 1 to 4</th>
                <th scope="col">People</th>
              </tr>
            </thead>
            <tbody>
              {paths.slice(0, TABLE_PATHS).map((row) => {
                const path = row.slice(0, 4),
                  count = row[4];
                return (
                  <tr key={path.join("-")}>
                    <td>{pathLabel(path)}</td>
                    <td>
                      <a
                        href={hrefFor(
                          path.map((s, w) => ({ wave: w + 1, state: views[s].key })),
                        )}
                      >
                        {formatNumber(count)}
                      </a>
                      <span className={tables.share}>
                        {formatPercent(data.size > 0 ? count / data.size : 0)}
                      </span>
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </Disclosure>
    </figure>
  );
}
