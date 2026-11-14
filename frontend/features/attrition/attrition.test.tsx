import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import fixture from "../../../tests/fixtures/phase7/attrition.json";
import weightedFixture from "../../../tests/fixtures/phase7/attrition_weighted.json";
import { backendJson } from "@/lib/backend";
import { formatNumber as n } from "@/ui";
import { attritionSchema, loadAttrition } from "./api";
import { AttritionSummary } from "./components/AttritionSummary";
import { WhoDropsOut } from "./components/WhoDropsOut";

vi.mock("@/lib/backend", async (original) => ({
  ...(await original<typeof import("@/lib/backend")>()),
  backendJson: vi.fn(),
}));

const data = attritionSchema.parse(fixture);
const weighted = attritionSchema.parse(weightedFixture);
const selection = new URLSearchParams("wave=1&cohort=c1&f=age%3A0..14");
const titles = new Map([
  ["age", "Age"],
  ["gender", "Gender"],
  ["race", "Population group"],
  ["highest_education", "Highest education"],
  ["employment_status", "Employment status"],
  ["household_income", "Household income"],
]);

const backend = vi.mocked(backendJson);
beforeEach(() => backend.mockReset());

describe("the /attrition payload", () => {
  it("parses the P7-0 fixture", () => {
    expect(data.baseline_wave).toBe(1);
    expect(data.waves.map((wave) => wave.wave)).toEqual([2, 3, 4]);
    expect(data.waves[2].counts).toEqual([22161, 2800, 1796, 2231, 2128, 25]);
    expect(data.comparisons.map((comparison) => comparison.unit)).toContain("households");
    expect(data.weighting).toBeNull();
    expect(data.size_n).toBeUndefined();
  });

  it("parses a weighted payload, with its n beside every estimate", () => {
    expect(weighted.weighting).toMatchObject({ kind: "cs", unit: "people", wave: 1 });
    expect(weighted.size_n).toBe(weighted.weighting?.covered);
    expect(weighted.size).toBe(weighted.weighting?.population);
    for (const wave of weighted.waves) expect(wave.n).toHaveLength(wave.counts.length);
    for (const comparison of weighted.comparisons) {
      expect(comparison.missing_n).toHaveLength(2);
      for (const row of comparison.rows) expect(row.n).toHaveLength(2);
    }
  });

  it("rejects an unknown class, a wave outside 1–4, the old unit names and a partial weighting", () => {
    expect(() => attritionSchema.parse({ ...fixture, classes: ["gone"] })).toThrow();
    expect(() => attritionSchema.parse({ ...fixture, at: 5 })).toThrow();
    expect(() => attritionSchema.parse({ ...fixture, weighting: { kind: "cs" } })).toThrow();
    const comparison = { ...fixture.comparisons[0], unit: "person" };
    expect(() =>
      attritionSchema.parse({ ...fixture, comparisons: [comparison] }),
    ).toThrow();
  });

  it("loads from /attrition with the cohort and parameters", async () => {
    backend.mockResolvedValue(data);
    await loadAttrition(new URLSearchParams("cohort=c1&wave=1&at=3&a=age"), {
      at: 3,
      a: ["age"],
      weights: null,
    });
    expect(backend.mock.calls[0][0]).toBe("/attrition?cohort=c1&wave=1&at=3&a=age");
  });
});

describe("a weighted attrition", () => {
  const html = renderToStaticMarkup(<AttritionSummary data={weighted} selection={selection} />);
  const drops = renderToStaticMarkup(<WhoDropsOut data={weighted} titles={titles} />);

  it("says how many people carry the weight and shows each class's n", () => {
    const { covered, uncovered } = weighted.weighting!;
    expect(html).toContain(`${n(covered)} of ${n(covered + uncovered)} people carry this weight`);
    expect(html).not.toContain("unweighted people");
    const last = weighted.waves.find((wave) => wave.wave === weighted.at)!;
    expect(html).toContain(`<th scope="col">n</th>`);
    expect(html).toContain(n(last.n![0]));
  });

  it("shows the people behind each attrition rate", () => {
    const row = weighted.comparisons[0].rows[0];
    expect(drops).toContain(n(row.n![0] + row.n![1]));
  });
});

describe("AttritionSummary", () => {
  const html = renderToStaticMarkup(<AttritionSummary data={data} selection={selection} />);

  it("lists each class in the wave followed to, with its people", () => {
    const rows = [...html.matchAll(/<tr><th scope="row">([^<]*)<\/th><td data-numeric="">(.*?)<\/td>/g)];
    expect(rows.map(([, label]) => label)).toEqual([
      "Retained",
      "Attrited",
      "Not followed",
      "Deceased",
      "No wave evidence",
      "Not recorded",
    ]);
    expect(html).toContain(n(22161));
    expect(html).toContain("11.2%");
  });

  it("links each class that a filter expresses to the overview with the scope and the filter", () => {
    const links = [...html.matchAll(/<a href="(\/\?[^"]*)"[^>]*>([^<]*)<\/a>/g)].map(
      ([, target, text]) => [new URL(target.replaceAll("&amp;", "&"), "http://app"), text] as const,
    );
    expect(links.map(([, text]) => text)).toEqual([n(22161), n(2800), n(1796), n(2231)]);
    const [retained] = links[0];
    expect(retained.pathname).toBe("/");
    expect(retained.searchParams.get("cohort")).toBe("c1");
    expect(retained.searchParams.get("wave")).toBe("1");
    expect(retained.searchParams.getAll("f")).toEqual([
      "age:0..14",
      "interview_outcome:interviewed@4",
    ]);
  });

  it("shows the classes without a filter as counts, not links", () => {
    expect(html).toContain(n(2128));
    expect(html).not.toContain(`>${n(2128)}</a>`);
  });
});

describe("WhoDropsOut", () => {
  const html = renderToStaticMarkup(<WhoDropsOut data={data} titles={titles} />);

  it("has a panel per concept with the rate of each baseline row in its table", () => {
    expect(html.match(/<h2[^>]*>([^<]*)<\/h2>/g)?.length).toBe(data.comparisons.length);
    expect(html).toContain("Population group");
    expect(html).toContain(
      `<th scope="row">White</th><td data-numeric="">581</td><td data-numeric="">434</td><td data-numeric="">42.8%</td><td data-numeric="">${n(1015)}</td>`,
    );
  });

  it("names households for a household concept, and shows missing counts and medians", () => {
    expect(html).toContain("attrited households");
    expect(html).toContain("Median at baseline: 19 retained, 23 attrited.");
  });

  it("states that nobody is in a row rather than showing a rate", () => {
    const empty = {
      ...data,
      comparisons: [
        {
          ...data.comparisons[1],
          rows: [{ key: "male", label: "Male", retained: 0, attrited: 0, rate: null }],
        },
      ],
    };
    expect(renderToStaticMarkup(<WhoDropsOut data={empty} titles={titles} />)).toContain("no one");
  });

  it("fails loudly for a concept the catalogue lacks", () => {
    expect(() => renderToStaticMarkup(<WhoDropsOut data={data} titles={new Map()} />)).toThrow(
      /no concept/,
    );
  });
});
