import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import { BarList, Heatmap } from "@/ui/charts";
import { WeightToggle } from "./components/WeightToggle";
import { WeightingNote, WeightsProblem } from "./components/WeightingNote";

const NBSP = " ";
let current = "wave=1&cohort=c1&f=age:15..64&weights=cs";
vi.mock("next/navigation", () => ({
  usePathname: () => "/cohort",
  useSearchParams: () => new URLSearchParams(current),
}));

const hrefs = (html: string) =>
  [...html.matchAll(/href="([^"]+)"/g)].map((m) => m[1].replaceAll("&amp;", "&"));
const query = (href: string) => new URL(href, "http://app").searchParams;


describe("WeightToggle", () => {
  it("links Unweighted and Weighted, keeping the rest of the URL", () => {
    current = "wave=1&cohort=c1&f=age:15..64&weights=cs&c=age";
    const html = renderToStaticMarkup(<WeightToggle />),
      [unweighted, weighted] = hrefs(html).map(query);
    expect(hrefs(html)).toHaveLength(2);
    expect(unweighted.has("weights")).toBe(false);
    expect(weighted.get("weights")).toBe("cs");
    for (const q of [unweighted, weighted]) {
      expect(q.get("cohort")).toBe("c1");
      expect(q.get("f")).toBe("age:15..64");
      expect(q.get("c")).toBe("age");
    }
    expect(html).toMatch(/aria-current="true"[^>]*><span>Weighted<\/span>/);
  });

  it("marks Unweighted current without weights", () => {
    current = "wave=2";
    expect(renderToStaticMarkup(<WeightToggle />)).toMatch(
      /aria-current="true"[^>]*><span>Unweighted<\/span>/,
    );
  });

  it("offers Panel as a link when the cohort starts at wave 1", () => {
    current = "wave=1&weights=panel";
    const html = renderToStaticMarkup(<WeightToggle panel="enabled" />);
    expect(hrefs(html).map((h) => query(h).get("weights"))).toEqual([null, "cs", "panel"]);
    expect(html).toMatch(/aria-current="true"[^>]*><span>Panel<\/span>/);
  });

  it("disables Panel with its reason for another baseline", () => {
    current = "wave=3";
    const html = renderToStaticMarkup(<WeightToggle panel="disabled" />);
    expect(hrefs(html)).toHaveLength(2);
    expect(html).toMatch(/<button[^>]*disabled=""[^>]*title="Panel weights need a cohort followed from wave 1"[^>]*>Panel<\/button>/);
  });

  it("does not offer Panel on a single-wave page", () => {
    current = "wave=2";
    expect(renderToStaticMarkup(<WeightToggle />)).not.toContain("Panel");
  });
});

describe("WeightsProblem", () => {
  const message =
    "Panel weights follow the wave-1 population across waves and don't apply to a single-wave view. Use cross-sectional weights.";
  const html = renderToStaticMarkup(
    <WeightsProblem
      message={message}
      path="/"
      search={new URLSearchParams("wave=2&weights=panel&cohort=c1")}
    />,
  );

  it("shows the API's reason and never switches the weights itself", () => {
    expect(html).toContain(message.replaceAll("'", "&#x27;"));
    expect(html).toContain('role="alert"');
  });

  it("links to cross-sectional weights and to unweighted, keeping the rest", () => {
    const [cs, unweighted] = hrefs(html).map(query);
    expect(html).toContain("Use cross-sectional weights</a>");
    expect(html).toContain("Show unweighted</a>");
    expect(cs.get("weights")).toBe("cs");
    expect(unweighted.has("weights")).toBe(false);
    for (const q of [cs, unweighted]) {
      expect(q.get("wave")).toBe("2");
      expect(q.get("cohort")).toBe("c1");
    }
  });
});

describe("WeightingNote", () => {
  it("shows the chip, the coverage line and a link to the weight concept", () => {
    const weighting = {
      kind: "cs" as const,
      concept: "household_weight",
      wave: 2 as const,
      unit: "people" as const,
      covered: 30285,
      uncovered: 4931,
      population: 48506524,
    };
    const html = renderToStaticMarkup(<WeightingNote weighting={weighting} className="note" />);
    expect(html).toContain("Weighted (cross-sectional weight, wave 2)");
    expect(html).toContain(`30${NBSP}285 of 35${NBSP}216 people carry this weight`);
    expect(hrefs(html)).toEqual(["/concepts/household_weight"]);
  });
});

describe("weighted BarList", () => {
  const rows = [
    { key: "a", label: "Married", count: 11234567, n: 6012, share: 0.221 },
    { key: "b", label: "Widowed", count: 80000, n: 12, share: 0.002 },
    { key: "c", label: "No record", count: 5594597, n: 3753, share: 0.1, missing: "code" as const },
  ];
  const html = renderToStaticMarkup(
    <BarList rows={rows} total={27256596} totalN={16030} unit="people" caption="Marital status" />,
  );

  it("writes the share first, then the estimate and its n, in each row's accessible label", () => {
    expect(html).toContain(`aria-label="22.1% · ≈11${NBSP}200${NBSP}000 people · n = 6${NBSP}012"`);
    expect(html).toContain(`title="Married: 22.1% · ≈11${NBSP}200${NBSP}000 people · n = 6${NBSP}012"`);
  });

  it("marks a row under 30 units as low n: italic, and said in its label", () => {
    expect(html).toContain(`aria-label="0.2% · ≈80${NBSP}000 people · n = 12 · low n"`);
    expect(html).toContain(`<em>≈80${NBSP}000</em>`);
    expect(html).not.toContain(`<em>≈11${NBSP}200${NBSP}000</em>`);
  });

  it("states the total's n in the caption", () => {
    expect(html).toContain(`≈27${NBSP}300${NBSP}000 with a value (n = 16${NBSP}030)`);
  });

  it("leaves an absent n absent", () => {
    const bare = renderToStaticMarkup(
      <BarList rows={[{ key: "a", label: "Married", count: 11234567, share: 0.221 }]} total={1} unit="people" />,
    );
    expect(bare).toContain(`aria-label="22.1% · ≈11${NBSP}200${NBSP}000 people"`);
    expect(bare).not.toContain("n =");
  });

  it("keeps an unweighted list as it was", () => {
    const plain = renderToStaticMarkup(<BarList rows={rows.slice(0, 1)} total={100} />);
    expect(plain).toContain(`11${NBSP}234${NBSP}567`);
    expect(plain).not.toContain("≈");
    expect(plain).not.toContain("aria-label=");
  });
});

describe("weighted Heatmap", () => {
  const html = renderToStaticMarkup(
    <Heatmap
      rowLabel="Marital status"
      colLabel="Gender"
      rows={["Married", "Widowed"]}
      cols={["Male", "Female"]}
      cells={[
        [3505044, 3772524],
        [10000, 60000],
      ]}
      n={[
        [1737, 2148],
        [4, 25],
      ]}
      unit="people"
      basis="row"
      basisHref={() => "/"}
      cellHref={() => "/people"}
    />,
  );

  it("labels each cell with its share, estimate and unweighted n", () => {
    expect(html).toContain(
      `aria-label="Married × Male: 48.2% · ≈3${NBSP}510${NBSP}000 people · n = 1${NBSP}737"`,
    );
  });

  it("marks cells under 30 as low n", () => {
    expect(html).toContain(`aria-label="Widowed × Male: 14.3% · ≈10${NBSP}000 people · n = 4 · low n"`);
    expect(html).toContain(`<em>≈10${NBSP}000</em>`);
    expect(html).toContain(`<em>≈60${NBSP}000</em>`);
    expect(html).not.toContain(`<em>≈3${NBSP}510${NBSP}000</em>`);
  });

  it("gives a total its summed n", () => {
    expect(html).toContain(`title="Total: ≈7${NBSP}280${NBSP}000 people · n = 3${NBSP}885"`);
  });
});

