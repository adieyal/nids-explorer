import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import cardsFixture from "../../../tests/fixtures/trajectories/household_cards.json";
import filmstripFixture from "../../../tests/fixtures/trajectories/filmstrip.json";
import type { Metadata } from "@/lib/protocol";
import {
  filmstripSchema,
  householdCardsSchema,
  hydrateCards,
  hydrateFilmstrip,
} from "./api";
import { Filmstrip } from "./components/Filmstrip";
import { HouseholdCards } from "./components/HouseholdCards";

vi.mock("@/features/shell", () => ({ useNavigate: () => () => undefined }));

// A catalogue holding just the variables the fixtures name.
const variable = (id: string) => {
  const [wave, module, name] = id.split(":");
  return { wave: Number(wave), module, name, source_name: name, label: name, source: "", codes: {} };
};
const ids = [
  "1:link:mother_pid",
  "2:link:mother_pid",
  ...cardsFixture.cards.map((card) => card.variable_id),
];
const catalog = {
  variables: Object.fromEntries(ids.map((id) => [id, variable(id)])),
} as unknown as Metadata;

describe("filmstrip", () => {
  const frames = hydrateFilmstrip(filmstripSchema.parse(filmstripFixture), catalog);

  it("resolves each frame's family from the shared tables", () => {
    expect(frames.map((f) => f.hhid)).toEqual([101011, 201455, null, null]);
    const first = frames[0];
    if (first.hhid === null) throw new Error("expected a household");
    expect(first.family.nodes.map((n) => n.pid)).toEqual([30101, 30102, 30103]);
    expect(first.family.links[0].evidence[0].field).toBe("link.mother_pid");
    expect(first.layout.width).toBe(380);
  });

  it("shows four frames, links the other households and marks where the line stops", () => {
    const html = renderToStaticMarkup(
      <Filmstrip frames={frames} wave={2} scope={new URLSearchParams({ cohort: "c1" })} />,
    );
    expect(html.match(/<li /g)).toHaveLength(4);
    expect(html).toContain('href="/households/1/101011?cohort=c1"');
    expect(html).not.toContain('href="/households/2/201455"');
    expect(html).toContain("3 residents shared with W2");
    expect(html).toContain("No household in wave 3 shares residents");
    expect(html).toContain("data-person-id");
  });
});

describe("household cards", () => {
  const cards = hydrateCards(
    householdCardsSchema.parse(cardsFixture),
    [
      { key: "household_income", title: "Household income", kind: "money", unit: "rand per month", note: "" },
      { key: "household_spending", title: "Household spending", kind: "money", unit: "rand per month", note: "" },
    ],
    catalog,
  );

  it("takes curated titles from the concepts and automatic ones from the payload", () => {
    expect(cards.cards.map((c) => c.indicator.title)).toEqual([
      "Household income",
      "Household spending",
      "Household received a grant",
    ]);
  });

  it("renders a ConceptCard per concept with domain tabs", () => {
    const html = renderToStaticMarkup(
      <HouseholdCards
        cards={cards}
        domains={[
          { id: "finances", name: "Finances" },
          { id: "family", name: "Family and household" },
        ]}
        domainHref={(id) => `/households/1/101011?domain=${id}`}
      />,
    );
    expect(html.match(/class="indicator-card"/g)).toHaveLength(3);
    expect(html).toContain('aria-current="page"');
    expect(html).toContain("?domain=family");
  });

  it("explains a domain without household measures", () => {
    const html = renderToStaticMarkup(
      <HouseholdCards cards={{ domain: "work", cards: [] }} domains={[]} domainHref={() => ""} />,
    );
    expect(html).toContain("This domain has no household measures");
  });
});
