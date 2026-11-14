import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import crosstabFixture from "../../../tests/fixtures/phase7/crosstab_weighted.json";
import distributionFixture from "../../../tests/fixtures/phase7/distribution_weighted.json";
import { crosstabSchema, distributionSchema, type ChartResult } from "./api";
import { ChartCard } from "./components/ChartCard";

vi.mock("next/navigation", () => ({
  usePathname: () => "/",
  useSearchParams: () => new URLSearchParams("wave=2&weights=cs"),
}));
vi.mock("@/features/shell", () => ({ useNavigate: () => () => undefined }));
vi.mock("./actions", () => ({ chartData: vi.fn() }));

const NBSP = " ";
const render = (initial: ChartResult, text: string) =>
  renderToStaticMarkup(
    <ChartCard
      text={text}
      initial={initial}
      concepts={[]}
      selection="wave=2&weights=cs"
      onChange={() => undefined}
    />,
  );

describe("the weighted chart fixtures", () => {
  it("parse with the chart schemas", () => {
    const distribution = distributionSchema.parse(distributionFixture);
    expect(distribution.n).toBe(16030);
    expect(distribution.weighting?.unit).toBe("people");
    if (distribution.kind !== "category") throw new Error("a category chart");
    expect(distribution.bars[0]?.n).toBe(3885);
    expect(distribution.missing_n?.missing_code).toBe(3753);
    const crosstab = crosstabSchema.parse(crosstabFixture);
    expect(crosstab.cells[0]?.[0]?.n).toBe(1737);
    expect(crosstab.row_n?.[0]).toBe(3885);
    expect(crosstab.column_n).toEqual([6821, 9204]);
    expect(crosstab.n).toBe(16025);
    expect(crosstab.weighting?.population).toBe(48504265);
  });
});

describe("ChartCard weighted", () => {
  it("says how a distribution was weighted and shows each bar's estimate and n", () => {
    const html = render(
      {
        chart: { kind: "distribution", data: distributionSchema.parse(distributionFixture) },
        titles: { marital_status: "Marital status" },
      },
      "marital_status",
    );
    expect(html).toContain("Weighted (cross-sectional weight, wave 2)");
    expect(html).toContain(`30${NBSP}285 of 35${NBSP}216 people carry this weight`);
    expect(html).toContain(`7${NBSP}260${NBSP}000 people · n = 3${NBSP}885`);
    expect(html).toContain(`(n = 16${NBSP}030)`);
  });

  it("shows a crosstab's cells with their n and its total's n", () => {
    const html = render(
      {
        chart: { kind: "crosstab", data: crosstabSchema.parse(crosstabFixture) },
        titles: { marital_status: "Marital status", gender: "Gender" },
      },
      "marital_status:by=gender",
    );
    expect(html).toContain("Weighted (cross-sectional weight, wave 2)");
    expect(html).toContain(`≈3${NBSP}510${NBSP}000 people · n = 1${NBSP}737`);
    expect(html).toContain(`(n = 16${NBSP}025)`);
  });

  it("shows an unweighted chart without a weighting note or an estimate", () => {
    const html = render(
      {
        chart: {
          kind: "distribution",
          data: distributionSchema.parse({
            ...distributionFixture,
            weighting: null,
            n: undefined,
            missing_n: undefined,
            bars: distributionFixture.bars.map(({ n: _n, ...bar }) => bar),
          }),
        },
        titles: {},
      },
      "marital_status",
    );
    expect(html).not.toContain("Weighted");
    expect(html).not.toContain("≈");
    expect(html).not.toContain("n =");
  });
});
