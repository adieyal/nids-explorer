import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import dotsFixture from "../../../../tests/fixtures/trajectories/dots.json";
import matrixFixture from "../../../../tests/fixtures/trajectories/matrix.json";
import peopleFixture from "../../../../tests/fixtures/trajectories/people.json";
import sankeyFixture from "../../../../tests/fixtures/trajectories/sankey.json";
import { dotsSchema, matrixSchema, peopleSchema, sankeySchema } from "../api";
import { formatAt, type At } from "../params";
import { IndividualsView } from "./IndividualsView";
import { SankeyDiagram } from "./SankeyDiagram";
import { TransitionMatrix } from "./TransitionMatrix";

vi.mock("@/features/shell", () => ({ useNavigate: () => () => undefined }));

const labels = {
  "*missing": "Not recorded",
  "*deceased": "Recorded deceased",
  "*no_evidence": "No wave evidence",
};
const hrefFor = (at: At[]) =>
  `/cohort?${at.map((a) => `at=${encodeURIComponent(formatAt(a))}`).join("&")}`;
const hrefs = (html: string) =>
  [...html.matchAll(/href="([^"]+)"/g)].map((m) => m[1].replaceAll("&amp;", "&"));

describe("fixtures", () => {
  it("parse with the trajectory schemas", () => {
    expect(sankeySchema.parse(sankeyFixture).flows.length).toBeGreaterThan(0);
    expect(matrixSchema.parse(matrixFixture).matrix.counts.length).toBe(8);
    expect(dotsSchema.parse(dotsFixture).dots.paths.length).toBeGreaterThan(0);
    expect(peopleSchema.parse(peopleFixture).people).toHaveLength(40);
  });
});

describe("SankeyDiagram", () => {
  const data = sankeySchema.parse(sankeyFixture),
    html = renderToStaticMarkup(
      <SankeyDiagram data={data} labels={labels} hrefFor={hrefFor} />,
    );

  it("draws a bar per wave and a band per flow, each a link to its people", () => {
    expect(html.match(/<svg/g)).toHaveLength(3);
    expect(html.match(/<path /g)).toHaveLength(data.flows.length);
    const [fromWave, source, target] = data.flows[0];
    expect(hrefs(html)).toContain(
      hrefFor([
        { wave: fromWave, state: data.states[source].key },
        { wave: fromWave + 1, state: data.states[target].key },
      ]),
    );
    expect(hrefs(html)).toContain(hrefFor([{ wave: 2, state: "*deceased" }]));
  });

  it("draws special states as neutral hatches, never a hue", () => {
    expect(html).toContain('data-swatch="missing"');
    expect(html).toContain('data-swatch="deceased"');
    expect(html).toContain('data-swatch="no_evidence"');
    // Value states take the categorical slots in state order.
    expect(html).toContain("background:#2a6fb8");
    expect(html).toContain("Recorded deceased");
  });

  it("has a table view with every count", () => {
    expect(html).toContain("Show table");
    expect(html).toContain("People in each state, by wave");
    expect(html).toContain("5\u00a0012");
  });

  it("highlights the selected flow", () => {
    const [fromWave, source, target] = data.flows[0];
    const selected = renderToStaticMarkup(
      <SankeyDiagram
        data={data}
        labels={labels}
        hrefFor={hrefFor}
        selected={[
          { wave: fromWave, state: data.states[source].key },
          { wave: fromWave + 1, state: data.states[target].key },
        ]}
      />,
    );
    expect(selected.match(/data-selected=""/g)).toHaveLength(1);
  });
});

describe("TransitionMatrix", () => {
  const data = matrixSchema.parse(matrixFixture),
    html = renderToStaticMarkup(
      <TransitionMatrix
        data={data}
        labels={labels}
        basis="row"
        hrefFor={hrefFor}
        basisHref={(b) => `/cohort?pct=${b}`}
        pairHref={(from, to) => `/cohort?from=${from}&to=${to}`}
      />,
    );

  it("links every cell to the people moving between the two states", () => {
    const { from, to } = data.matrix;
    expect(hrefs(html)).toContain(
      hrefFor([
        { wave: from, state: data.states[0].key },
        { wave: to, state: data.states[0].key },
      ]),
    );
  });

  it("leaves out states nobody holds in the from wave", () => {
    // Nobody is deceased or without evidence in the baseline wave.
    expect(html).not.toMatch(/<th scope="row"[^>]*>Recorded deceased/);
    expect(html).toContain("/cohort?from=2&amp;to=3");
  });
});

describe("IndividualsView", () => {
  const data = dotsSchema.parse(dotsFixture);

  it("says the cohort is over the cap and offers the other views", () => {
    const html = renderToStaticMarkup(
      <IndividualsView
        data={data}
        labels={labels}
        query=""
        hrefFor={hrefFor}
        flowsHref="/cohort"
        matrixHref="/cohort?view=matrix"
      />,
    );
    expect(html).toContain("too many to draw one dot each");
    expect(hrefs(html)).toEqual(["/cohort", "/cohort?view=matrix"]);
    expect(html).not.toContain("<canvas");
  });

  it("draws the dots and lists the path groups under the cap", () => {
    const small = { ...data, size: 106 };
    const html = renderToStaticMarkup(
      <IndividualsView
        data={small}
        labels={labels}
        query="wave=1"
        hrefFor={hrefFor}
        flowsHref="/cohort"
        matrixHref="/cohort?view=matrix"
      />,
    );
    expect(html).toContain("<canvas");
    expect(html).toContain("The 50 largest of");
    const [a, b, c, d] = data.dots.paths[0];
    expect(hrefs(html)).toContain(
      hrefFor([a, b, c, d].map((s, w) => ({ wave: w + 1, state: data.states[s].key }))),
    );
  });
});
