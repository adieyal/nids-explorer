import { readFileSync } from "node:fs";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import {
  BarList,
  CATEGORICAL,
  Heatmap,
  Legend,
  SEQUENTIAL,
  Sparkline,
  StackedBars,
  WAVE_COLOURS,
  WaveGrid,
  WaveRuler,
} from "./index";

const html = (node: React.ReactNode) => renderToStaticMarkup(node);
const widths = (out: string) =>
  [...out.matchAll(/style="width:([\d.]+)%"/g)].map((m) => Number(m[1]));

describe("palette", () => {
  it("keeps the categorical order of the design audit", () => {
    expect(CATEGORICAL).toEqual([
      "#2a6fb8",
      "#d0592a",
      "#0e8a7a",
      "#a87a00",
      "#c2507f",
      "#2f7d1a",
      "#5f4bc9",
      "#c93c3b",
    ]);
  });

  it("mirrors the data tokens in styles/tokens.css", () => {
    const css = readFileSync(new URL("../../styles/tokens.css", import.meta.url), "utf8");
    const token = (name: string) =>
      css.match(new RegExp(`--${name}:\\s*(#[0-9a-f]{6})`))?.[1];
    CATEGORICAL.forEach((hex, i) => expect(token(`data-${i + 1}`)).toBe(hex));
    SEQUENTIAL.forEach((hex, i) => expect(token(`seq-${i + 1}`)).toBe(hex));
    for (const w of [1, 2, 3, 4] as const)
      expect(token(`wave-${w}`)).toBe(WAVE_COLOURS[w]);
  });
});

describe("BarList", () => {
  const rows = [
    { key: "a", label: "Not economically active", count: 11594, share: 0.478 },
    { key: "b", label: "Employed", count: 5797, share: 0.239 },
    { key: "c", label: "No record", count: 2898.5, share: 0, missing: "no_record" as const },
  ];

  it("scales bars to the largest row, not to 100 %", () => {
    expect(widths(html(<BarList rows={rows} total={24255} />))).toEqual([100, 50, 25]);
  });

  it("scales valued bars to the largest valued row; missing rows clamp at full width", () => {
    const big = [
      ...rows.slice(0, 2),
      { key: "m", label: "No record", count: 30000, share: 0, missing: "no_record" as const },
    ];
    expect(widths(html(<BarList rows={big} total={24255} />))).toEqual([100, 50, 100]);
  });

  it("puts missing rows below a rule and writes the one-line caption", () => {
    const out = html(<BarList rows={rows} total={24255} />);
    expect(out.indexOf('data-missing="no_record"')).toBeGreaterThan(out.indexOf("Employed"));
    expect(out).toContain("<figcaption");
    expect(out).toContain("24 255 with a value · 2 899 missing");
  });

  it("is a table with row headers, counts and shares", () => {
    const out = html(<BarList rows={rows.slice(0, 2)} total={24255} caption="Employment" />);
    expect(out).toMatch(/role="table" aria-label="Employment"/);
    expect(out).toMatch(/role="rowheader"[^>]*>Not economically active<\/span>/);
    expect(out).toContain("11 594");
    expect(out).toContain("47.8%");
    expect(out).not.toContain("missing");
  });

  it("collapses rows past maxRows behind Show all", () => {
    const many = Array.from({ length: 11 }, (_, i) => ({
      key: `k${i}`,
      label: `State ${i}`,
      count: 100 - i,
      share: 0.05,
    }));
    const out = html(<BarList rows={many} total={1000} />);
    const [visible, rest] = out.split("<details");
    expect(visible.match(/role="row"/g)).toHaveLength(8);
    expect(rest).toContain("Show all 11");
    expect(rest.match(/role="row"/g)).toHaveLength(3);
  });

  it("links a row label when the row has an href", () => {
    expect(
      html(<BarList rows={[{ ...rows[1], href: "/?f=employed" }]} total={10} />),
    ).toContain('href="/?f=employed"');
  });
});

describe("StackedBars", () => {
  const states = [
    { key: "married", label: "Married", slot: 1 as const },
    { key: "never", label: "Never married", slot: 5 as const },
    { key: "missing", label: "Missing", slot: "missing" as const },
  ];
  const rows = [
    {
      label: "W1",
      segments: [
        { key: "missing", label: "Missing", count: 5 },
        { key: "never", label: "Never married", count: 60 },
        { key: "married", label: "Married", count: 35 },
      ],
    },
  ];

  it("orders segments by state and labels only those of 8 % or more", () => {
    const out = html(<StackedBars rows={rows} states={states} percent />);
    const bar = out.slice(0, out.indexOf("<ul"));
    expect(bar.indexOf("Married: 35")).toBeLessThan(bar.indexOf("Never married: 60"));
    expect(bar).toContain(">35%<");
    expect(bar).toContain(">60%<");
    expect(bar).not.toContain(">5%<");
    expect(bar).toContain("background:var(--data-1)");
  });

  it("always has a legend and a table view", () => {
    const out = html(<StackedBars rows={rows} states={states} percent />);
    expect(out).toContain("<ul");
    expect(out).toMatch(/<details[^>]*><summary[^>]*>Show table<\/summary>/);
    expect(out).toContain("<table");
  });
});

describe("Heatmap", () => {
  const props = {
    rowLabel: "Age",
    colLabel: "Status",
    rows: ["15–24", "25–34"],
    cols: ["Employed", "Inactive"],
    cells: [
      [10, 30],
      [30, 30],
    ],
    basisHref: (b: string) => `/?pct=${b}`,
  };

  it("computes percentages on the chosen basis", () => {
    const col = html(<Heatmap {...props} basis="col" />);
    expect(col).toContain("25.0%"); // 10 of the 40 employed
    expect(col).toContain("Percent of each column");
    const row = html(<Heatmap {...props} basis="row" />);
    expect(row).toContain("75.0%"); // 30 of the 40 aged 15–24
  });

  it("shades with the sequential ramp and white text on the dark steps", () => {
    const out = html(<Heatmap {...props} basis="total" />);
    expect(out).toContain("background:var(--seq-6)");
    expect(out).toMatch(/data-step="5"/);
  });

  it("links each basis and scrolls inside a labelled region", () => {
    const out = html(<Heatmap {...props} basis="row" />);
    for (const b of ["row", "col", "total"]) expect(out).toContain(`href="/?pct=${b}"`);
    expect(out).toMatch(/role="region"[^>]*aria-label="Age by Status"/);
    expect(out).toContain("<tfoot>");
  });
});

describe("Sparkline", () => {
  it("leaves nulls as gaps and draws lone values as dots", () => {
    const out = html(<Sparkline values={[1, 2, null, 4]} highlight={4} />);
    expect(out.match(/<path/g)).toHaveLength(1);
    expect(out).toMatch(/<path d="M[\d.]+ [\d.]+ L[\d.]+ [\d.]+"/);
    expect(out.match(/<circle/g)).toHaveLength(2); // lone W4 value + highlight
    expect(out).toContain("W3 no value");
  });
});

describe("wave primitives and legend", () => {
  it("WaveRuler reads every wave's presence", () => {
    const out = html(<WaveRuler present={{ 1: true, 2: "partial", 3: false, 4: true }} />);
    expect(out).toContain(
      'aria-label="Waves: wave 1 present, wave 2 partly present, wave 3 absent, wave 4 present"',
    );
    const linked = html(
      <WaveRuler present={{ 1: true, 2: true, 3: false, 4: true }} hrefFor={(w) => `/w/${w}`} />,
    );
    expect(linked.match(/<a /g)).toHaveLength(4);
    expect(linked).toContain('aria-label="Wave 3: absent"');
  });

  it("WaveGrid is a table with the current wave marked", () => {
    const out = html(
      <WaveGrid
        current={2}
        rows={[{ key: "age", label: "Age", cells: { 1: "51", 2: "54", 3: "55", 4: "58" }, spark: [51, 54, 55, 58] }]}
      />,
    );
    expect(out.match(/<th scope="col"/g)).toHaveLength(5);
    expect(out).toContain("(current)");
    expect(out).toContain("<svg");
  });

  it("WaveGrid merges a gap wave into one hatched cell and marks the selected row", () => {
    const cells = { 1: "51", 2: "54", 3: null, 4: null };
    const out = html(
      <WaveGrid
        selected="income"
        heads={{ 1: "W1 head", 2: "W2 head", 3: "W3 head", 4: "W4 head" }}
        gaps={{ 3: { label: "Recorded deceased", swatch: "deceased" }, 4: { label: "No wave evidence", swatch: "missing" } }}
        rows={[
          { key: "age", label: "Age", cells },
          { key: "income", label: "Income", cells },
        ]}
      />,
    );
    expect(out).toContain("W3 head");
    expect(out).not.toContain(">Wave 3<");
    expect(out.match(/rowSpan="2"|rowspan="2"/g)).toHaveLength(2);
    expect(out).toContain('data-swatch="deceased"');
    expect(out).toContain('data-swatch="missing"');
    // Two rows, two observed waves each, and one merged cell per gap wave.
    expect(out.match(/<td/g)).toHaveLength(6);
    expect(out.match(/data-selected/g)).toHaveLength(1);
  });

  it("Legend names each swatch", () => {
    const out = html(
      <Legend items={[{ label: "Employed", slot: 1 }, { label: "No record", slot: "missing" }]} />,
    );
    expect(out).toContain('data-swatch="missing"');
    expect(out).toContain("Employed");
  });
});
