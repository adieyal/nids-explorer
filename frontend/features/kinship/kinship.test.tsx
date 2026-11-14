import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import relativesFixture from "../../../tests/fixtures/phase6/relatives.json";
import { relativesSchema, type Relatives } from "./api";
import { FamilyElsewhere } from "./components/FamilyElsewhere";

const render = (relatives: Relatives, scope = new URLSearchParams({ cohort: "c1" })) =>
  renderToStaticMarkup(<FamilyElsewhere relatives={relatives} scope={scope} />);

describe("relatives schema", () => {
  it("parses the §11.1 example", () => {
    const parsed = relativesSchema.parse(relativesFixture);
    expect(parsed.waves.map((wave) => wave.wave)).toEqual([3, 4]);
    expect(parsed.waves[0].relatives[2].missing).toBe("missing_code");
  });

  it("rejects a relative with a status and a missing reason, or neither", () => {
    const entry = { relation: "mother", pid: null, hhid: null, source: "x" };
    const parse = (extra: object) =>
      relativesSchema.parse({ pid: 1, waves: [{ wave: 1, hhid: null, relatives: [{ ...entry, ...extra }] }] });
    expect(() => parse({ status: "absent", missing: "no_record" })).toThrow();
    expect(() => parse({ status: null })).toThrow();
    expect(() => parse({ status: "absent" })).not.toThrow();
  });

  it("rejects an unknown status", () => {
    const wave = { wave: 1, hhid: null, relatives: [{ relation: "mother", pid: null, hhid: null, status: "nearby", source: "x" }] };
    expect(() => relativesSchema.parse({ pid: 1, waves: [wave] })).toThrow();
  });
});

describe("FamilyElsewhere", () => {
  const html = render(relativesSchema.parse(relativesFixture));

  it("is a grid of Mother, Father and Partner by W1 to W4", () => {
    expect(html).toContain("Parents and partner");
    for (const label of ["Mother", "Father", "Partner", "W1", "W2", "W3", "W4"]) expect(html).toContain(label);
  });

  it("shows a hatched column for a wave with no record", () => {
    expect(html.match(/No wave evidence/g)).toHaveLength(2); // W1 and W2
  });

  it("links a co-resident relative to their person page, with the scope", () => {
    expect(html).toContain("Same household");
    expect(html).toContain('href="/people/300112?cohort=c1&amp;wave=3"');
  });

  it("outlines a relative in another household and links both pages", () => {
    expect(html).toContain("Other household");
    expect(html).toContain('href="/households/4/401876?cohort=c1"');
    expect(html.match(/data-differs/g)).toHaveLength(1);
  });

  it("shows deceased as text and a missing code with its reason", () => {
    expect(html).toContain("Deceased");
    expect(html).toContain("missing code");
    expect(html).not.toContain("Person null");
  });

  it("marks a relation the API left out, and the outline in a legend", () => {
    expect(html).toContain("Not recorded"); // father and partner in W4
    expect(html).toContain("Outlined:");
  });

  it("shows a no-record reason hatched", () => {
    const wave = { wave: 1, hhid: null, relatives: [{ relation: "mother", pid: null, hhid: null, status: null, missing: "no_record", source: "x" }] };
    const out = render(relativesSchema.parse({ pid: 1, waves: [wave] }));
    expect(out).toContain("no record");
    expect(out).toContain("data-hatched");
  });

  it("shows no relatives, only gaps, for a person with no records", () => {
    const out = render({ pid: 1, waves: [] });
    expect(out.match(/No wave evidence/g)).toHaveLength(4); // one merged cell per wave column
    expect(out).not.toContain("Same household");
  });
});
