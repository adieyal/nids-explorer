import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import networkFixture from "../../../tests/fixtures/phase6/network.json";
import { networkSchema, type Network } from "./api";
import { HouseholdNetwork } from "./components/HouseholdNetwork";
import { COLUMN_GAP, HEADER_HEIGHT, MARGIN, NODE_HEIGHT, NODE_WIDTH, layoutNetwork } from "./network-layout";

// A network of nodes `[wave, hhid]` and links `[first, second]`.
const network = (nodes: [number, number][], links: [number, number][] = []): Network => ({
  anchor: 0,
  nodes: nodes.map(([wave, hhid]) => [wave, hhid, [1]]),
  links: links.map(([first, second]) => [first, second, [1], true]),
  main_line: [0, null, null, null],
});
const COLUMN = NODE_WIDTH + COLUMN_GAP;

describe("network schema", () => {
  it("parses the §11.2 example", () => {
    const parsed = networkSchema.parse(networkFixture);
    expect(parsed.nodes).toHaveLength(3);
    expect(parsed.links[1]).toEqual([0, 2, [105], false]);
    expect(parsed.main_line).toEqual([0, 1, null, null]);
  });

  it("rejects a link to a node that is not listed", () => {
    expect(() => networkSchema.parse({ ...networkFixture, links: [[0, 3, [101], true]] })).toThrow(
      /does not list/,
    );
  });

  it("rejects a main line that is not four entries", () => {
    expect(() => networkSchema.parse({ ...networkFixture, main_line: [0, 1] })).toThrow();
  });
});

describe("layoutNetwork", () => {
  it("puts each wave in its own column, left to right", () => {
    const layout = layoutNetwork(network([[1, 10], [2, 20], [4, 40]], [[0, 1]]));
    expect(layout.nodes.map((node) => node.x)).toEqual([MARGIN, MARGIN + COLUMN, MARGIN + 3 * COLUMN]);
    expect(layout.width).toBe(2 * MARGIN + 4 * NODE_WIDTH + 3 * COLUMN_GAP);
  });

  it("orders a column by the barycentre of the previous column's linked nodes", () => {
    // By hhid X (10) would come first, but it links to the lower-placed B.
    const layout = layoutNetwork(
      network([[1, 100], [1, 200], [2, 10], [2, 20]], [[1, 2], [0, 3]]),
    );
    const [, , x, y] = layout.nodes;
    expect(y.y).toBeLessThan(x.y);
  });

  it("breaks ties by hhid", () => {
    const layout = layoutNetwork(parsedFixture());
    expect(layout.nodes[1].y).toBeLessThan(layout.nodes[2].y); // 201455 before 203311
  });

  it("sizes the height by the tallest column and centres the shorter ones", () => {
    const layout = layoutNetwork(parsedFixture()),
      [one, two, three] = layout.nodes;
    expect(three.y - two.y).toBeGreaterThan(NODE_HEIGHT);
    expect(one.y).toBeCloseTo((two.y + three.y) / 2);
    expect(layout.height).toBeGreaterThan(three.y + NODE_HEIGHT);
  });

  it("lays out a single node", () => {
    const layout = layoutNetwork(network([[3, 300]]));
    expect(layout.nodes).toEqual([{ x: MARGIN + 2 * COLUMN, y: HEADER_HEIGHT + MARGIN }]);
    expect(layout.height).toBeGreaterThan(HEADER_HEIGHT + MARGIN + NODE_HEIGHT);
  });
});

function parsedFixture() {
  return networkSchema.parse(networkFixture);
}

describe("HouseholdNetwork", () => {
  const html = renderToStaticMarkup(
    <HouseholdNetwork network={parsedFixture()} scope={new URLSearchParams({ cohort: "c1", vs: "c2" })} />,
  );

  it("labels and links each household, carrying the scope", () => {
    expect(html).toContain("Household over time");
    expect(html).toContain("Household 201455");
    expect(html).toContain("4 residents");
    expect(html).toContain('href="/households/2/203311?cohort=c1&amp;vs=c2"');
  });

  it("marks the anchor and the main line", () => {
    expect(html.match(/data-anchor/g)).toHaveLength(1);
    expect(html.match(/data-main-line/g)).toHaveLength(2);
  });

  it("draws links by shared residents, solid when they continue", () => {
    expect(html).toContain("<title>4 residents: 101, 102, 103, 104</title>");
    expect(html).toContain("<title>1 resident: 105</title>");
    expect(html).toMatch(/data-continues=""[^>]*stroke-width="5"/);
    expect(html).toMatch(/class="[^"]*link[^"]*" d="[^"]*" stroke-width="2"/);
  });

  it("caps a link's width", () => {
    const wide = renderToStaticMarkup(
      <HouseholdNetwork
        network={{ ...network([[1, 1], [2, 2]]), links: [[0, 1, Array.from({ length: 30 }, (_, i) => i), true]] }}
        scope={new URLSearchParams()}
      />,
    );
    expect(wide).toContain('stroke-width="6"');
  });

  it("captions splits and merges", () => {
    expect(html).toContain(">Split<");
    expect(html).not.toContain(">Merged<");
    const merged = renderToStaticMarkup(
      <HouseholdNetwork
        network={network([[1, 1], [1, 2], [2, 3]], [[0, 2], [1, 2]])}
        scope={new URLSearchParams()}
      />,
    );
    expect(merged).toContain(">Merged<");
  });

  it("explains the link styles and the main line in a key", () => {
    expect(html).toContain("</span>Continues</li>");
    expect(html).toContain("Linked, does not continue");
    expect(html).toContain("Main line");
  });

  it("offers the links as a table", () => {
    expect(html).toContain("Show as table");
    expect(html.match(/<tr>/g)).toHaveLength(3); // header and two links
    expect(html).toContain("<td>Yes</td>");
    expect(html).toContain("<td>No</td>");
  });

  it("renders the nodes in layout order, so Tab follows the visual order", () => {
    // Listed out of order: wave 2 first, then wave 1's higher hhid.
    const unordered = renderToStaticMarkup(
      <HouseholdNetwork network={network([[2, 5], [1, 9], [1, 3]])} scope={new URLSearchParams()} />,
    );
    const rendered = [...unordered.matchAll(/>Household (\d+)</g)].map((m) => m[1]);
    expect(rendered).toEqual(["3", "9", "5"]);
  });

  it("shows no diagram for a household with no linked households", () => {
    const single = renderToStaticMarkup(
      <HouseholdNetwork network={network([[2, 5]])} scope={new URLSearchParams()} />,
    );
    expect(single).toContain("This household has no linked households in other waves");
    expect(single).not.toContain("<svg");
  });
});
