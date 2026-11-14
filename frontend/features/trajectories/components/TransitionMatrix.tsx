import { SegmentedControl } from "@/ui";
import { Heatmap } from "@/ui/charts";
import type { MatrixTrajectory } from "../api";
import type { At, Basis } from "../params";
import { stateViews, type SpecialLabels } from "../states";
import styles from "./TransitionMatrix.module.css";

const WAVES = [1, 2, 3, 4];

// The transition matrix between two waves: rows are the states in `from`,
// columns the states in `to`, on the sequential ramp by the chosen percentage
// basis. States nobody holds in a wave are left out of that wave's side. Every
// cell is a link to its people. Weighted, the cells are estimates and the
// unweighted n of each is in its label. Server-rendered.
export function TransitionMatrix({
  data,
  labels,
  basis,
  hrefFor,
  basisHref,
  pairHref,
}: {
  data: MatrixTrajectory;
  labels: SpecialLabels;
  basis: Basis;
  hrefFor: (at: At[]) => string;
  basisHref: (basis: Basis) => string;
  pairHref: (from: number, to: number) => string;
}) {
  const views = stateViews(data.states, labels),
    { from, to, counts, n } = data.matrix,
    countsIn = (wave: number) => data.waves.find((w) => w.wave === wave)?.counts ?? [],
    rows = views.map((_, i) => i).filter((i) => (countsIn(from)[i] ?? 0) > 0),
    cols = views.map((_, i) => i).filter((i) => (countsIn(to)[i] ?? 0) > 0);
  return (
    <div className={styles.matrix}>
      <div className={styles.pair}>
        <SegmentedControl
          name="from"
          label="From wave"
          value={from}
          options={WAVES.slice(0, 3).map((w) => ({
            value: w,
            label: `From W${w}`,
            href: pairHref(w, to > w ? to : w + 1),
          }))}
        />
        <SegmentedControl
          name="to"
          label="To wave"
          value={to}
          options={WAVES.filter((w) => w > from).map((w) => ({
            value: w,
            label: `To W${w}`,
            href: pairHref(from, w),
          }))}
        />
      </div>
      <Heatmap
        rowLabel={`Wave ${from}`}
        colLabel={`Wave ${to}`}
        rows={rows.map((i) => views[i].label)}
        cols={cols.map((i) => views[i].label)}
        cells={rows.map((r) => cols.map((c) => counts[r]?.[c] ?? 0))}
        n={n && rows.map((r) => cols.map((c) => n[r]?.[c]))}
        unit={data.weighting?.unit}
        basis={basis}
        basisHref={basisHref}
        cellHref={(r, c) =>
          hrefFor([
            { wave: from, state: views[rows[r]].key },
            { wave: to, state: views[cols[c]].key },
          ])
        }
      />
    </div>
  );
}
