import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import matrixFixture from "../../../../tests/fixtures/phase7/trajectories_matrix_weighted.json";
import sankeyFixture from "../../../../tests/fixtures/phase7/trajectories_sankey_weighted.json";
import { matrixSchema, sankeySchema } from "../api";
import { SankeyDiagram } from "./SankeyDiagram";
import { TransitionMatrix } from "./TransitionMatrix";

vi.mock("@/features/shell", () => ({ useNavigate: () => () => undefined }));

const NBSP = "\u00a0";
const labels = {
  "*missing": "Not recorded",
  "*deceased": "Recorded deceased",
  "*no_evidence": "No wave evidence",
};
const hrefFor = () => "/cohort";

describe("the weighted trajectory fixtures", () => {
  it("parse with the trajectory schemas", () => {
    const matrix = matrixSchema.parse(matrixFixture);
    expect(matrix.n).toBe(15846);
    expect(matrix.weighting?.kind).toBe("cs");
    expect(matrix.weighting?.unit).toBe("people");
    expect(matrix.waves[0]?.n?.[0]).toBe(4598);
    expect(matrix.matrix.n?.[0]?.[0]).toBe(3745);
    const sankey = sankeySchema.parse(sankeyFixture);
    expect(sankey.flows[0]).toEqual([1, 0, 0, 5694272, 3745]);
  });
});

describe("weighted trajectory views", () => {
  it("shows the matrix's cells with their n", () => {
    const html = renderToStaticMarkup(
      <TransitionMatrix
        data={matrixSchema.parse(matrixFixture)}
        labels={labels}
        basis="row"
        hrefFor={hrefFor}
        basisHref={() => "/"}
        pairHref={() => "/"}
      />,
    );
    expect(html).toContain(`81.4% · ≈5${NBSP}690${NBSP}000 people · n = 3${NBSP}745`);
  });

  it("shows the Sankey's segments, flows and table with their n", () => {
    const data = sankeySchema.parse(sankeyFixture),
      html = renderToStaticMarkup(
        <SankeyDiagram data={data} labels={labels} hrefFor={hrefFor} />,
      );
    expect(html).toContain(`≈6${NBSP}990${NBSP}000 people · n = 4${NBSP}598`);
    expect(html).toContain(`≈5${NBSP}690${NBSP}000 people · n = 3${NBSP}745`);
    expect(html).toContain(`n = 4${NBSP}598`);
    expect(html).toContain("People (estimate of people)");
    expect(html).toContain(`≈26${NBSP}800${NBSP}000 people followed, n = 15${NBSP}846`);
  });

  it("marks a low-n flow in the Sankey", () => {
    const data = sankeySchema.parse(sankeyFixture),
      first = data.flows[0]!,
      flows: typeof data.flows = [[first[0], first[1], first[2], first[3], 7], ...data.flows.slice(1)],
      html = renderToStaticMarkup(
        <SankeyDiagram data={{ ...data, flows }} labels={labels} hrefFor={hrefFor} />,
      );
    expect(html).toContain("n = 7 · low n");
    expect(html).toContain("<em>n = 7 (low n)</em>");
  });

  it("is unchanged when unweighted", () => {
    const data = sankeySchema.parse({ ...sankeyFixture, weighting: null }),
      html = renderToStaticMarkup(<SankeyDiagram data={data} labels={labels} hrefFor={hrefFor} />);
    expect(html).not.toContain("≈");
    expect(html).toContain("People in each state, by wave (");
  });
});
