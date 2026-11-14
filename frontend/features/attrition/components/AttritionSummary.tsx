import Link from "next/link";
import { Panel, formatNumber, formatPercent } from "@/ui";
import { StackedBars, type StackedState } from "@/ui/charts";
import type { Attrition, AttritionClass, Weighting } from "../api";
import styles from "./Attrition.module.css";

// The class names the page shows, and the slot each wears (docs/design/phase7.md
// §3.4): attrited is the only emphasised hue. "Not recorded" has no slot in the
// design; it takes the one left over, slot 3.
const CLASS_VIEWS: Record<AttritionClass, Pick<StackedState, "label" | "slot">> = {
  retained: { label: "Retained", slot: 1 },
  attrited: { label: "Attrited", slot: 2 },
  not_followed: { label: "Not followed", slot: 4 },
  deceased: { label: "Deceased", slot: "deceased" },
  no_evidence: { label: "No wave evidence", slot: "missing" },
  unrecorded: { label: "Not recorded", slot: 3 },
};

// What a weighted count is, in words: the weight that was read and how many of the cohort carry it
// (docs/design/phase7.md §2.6, which W4's label.ts takes over).
function weightingText(weighting: Weighting): string {
  const total = weighting.covered + weighting.uncovered;
  return (
    `Weighted estimates for the population (${weighting.kind === "cs" ? "cross-sectional" : "panel"} ` +
    `weight, wave ${weighting.wave}). ${formatNumber(weighting.covered)} of ${formatNumber(total)} ` +
    `people carry this weight; the other ${formatNumber(weighting.uncovered)} are left out. ` +
    "Point estimates only, without standard errors."
  );
}

// "Who is still followed": the cohort's members in each wave after the
// baseline, by class, then the classes in the wave `at` as links to the
// overview. `selection` is the URL query the links carry: cohort scope,
// baseline wave and filters.
export function AttritionSummary({
  data,
  selection,
}: {
  data: Attrition;
  selection: URLSearchParams;
}) {
  const states: StackedState[] = data.classes.map((key) => ({ key, ...CLASS_VIEWS[key] })),
    rows = data.waves.map(({ wave, counts }) => ({
      label: `W${wave}`,
      segments: data.classes.map((key, index) => ({
        key,
        label: CLASS_VIEWS[key].label,
        count: counts[index],
      })),
    })),
    last = data.waves.find((wave) => wave.wave === data.at),
    overview = (text: string) => {
      const query = new URLSearchParams(selection);
      query.append("f", text);
      return `/?${query}`;
    };
  return (
    <Panel title="Who is still followed">
      <div className={styles.body}>
        <p className={styles.caption}>
          {formatNumber(data.size)} people in wave {data.baseline_wave}, by what became of them
          in each later wave.{" "}
          {data.weighting ? weightingText(data.weighting) : "Counts are unweighted people."}
        </p>
        {data.waves.length ? <StackedBars rows={rows} states={states} /> : null}
        {last ? (
          <div className={styles.scroll}>
            <table className={styles.table}>
              <caption className={styles.tableCaption}>Wave {data.at}</caption>
              <thead>
                <tr>
                  <th scope="col">Class</th>
                  <th scope="col">People</th>
                  <th scope="col">Share</th>
                  {last.n ? <th scope="col">n</th> : null}
                </tr>
              </thead>
              <tbody>
                {data.classes.map((key, index) => {
                  const text = data.class_filters[key],
                    people = last.counts[index];
                  return (
                    <tr key={key}>
                      <th scope="row">{CLASS_VIEWS[key].label}</th>
                      <td data-numeric="">
                        {text !== null ? (
                          <Link href={overview(text)} prefetch={false}>
                            {formatNumber(people)}
                          </Link>
                        ) : (
                          formatNumber(people)
                        )}
                      </td>
                      <td data-numeric="">
                        {data.size > 0 ? formatPercent(people / data.size) : null}
                      </td>
                      {last.n ? <td data-numeric="">{formatNumber(last.n[index])}</td> : null}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : null}
        <p className={styles.caption}>
          {data.rate === null
            ? `Nobody is retained or attrited in wave ${data.at}, so there is no attrition rate.`
            : `In wave ${data.at}, ${formatPercent(data.rate / 100)} of those retained or attrited are attrited.`}{" "}
          People can return: classes are per wave, never “ever lost”. No wave evidence and Not
          recorded have no filter, so they do not link.
        </p>
      </div>
    </Panel>
  );
}
