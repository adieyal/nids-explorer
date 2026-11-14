import { z } from "zod";
import type { ConceptCardData } from "@/features/domains";
import { familyLayoutSchema, indicatorSchema, waveSchema, type Family, type FamilyLayout } from "@/lib/api";
import { backendJson } from "@/lib/backend";
import {
  cardSchema,
  familyFor,
  familyRefSchema,
  familyTables,
  tablesSchema,
  variableFor,
  type Metadata,
} from "@/lib/protocol";

// The household page's endpoints (docs/design/phase3.md §4.6): the four-wave
// filmstrip of the household's main line and its domain cards. The PR 0
// fixtures in tests/fixtures/trajectories/ parse with these schemas.

const index = z.number().int().nonnegative();

export const filmstripSchema = z.object({
  frames: z.array(
    z.union([
      z.object({
        wave: waveSchema,
        hhid: z.number().int(),
        // Residents shared with the neighbouring frame towards the anchor;
        // null for the anchor itself.
        shared: z.number().int().nullable(),
        family: familyRefSchema,
        layout: index,
      }),
      // The main line does not reach this wave.
      z.object({ wave: waveSchema, hhid: z.null() }),
    ]),
  ),
  family_tables: tablesSchema,
  layouts: z.array(familyLayoutSchema),
});

export const householdCardsSchema = z.object({
  domain: z.string(),
  cards: z.array(cardSchema),
  // Automatic concepts only; curated ones are in the concept catalogue.
  indicators: z.record(z.string(), indicatorSchema.shape.indicator),
});

// `GET /households/<wave>/<hhid>/network` (docs/design/phase6.md §11.2): the
// anchor's component of linked households across the waves. The §11.2
// example, tests/fixtures/phase6/network.json, parses with this.
const pids = z.array(z.number().int());

export const networkSchema = z
  .object({
    // Node indices below index `nodes`.
    anchor: index,
    // [wave, hhid, resident pids], ordered by wave then hhid.
    nodes: z.array(z.tuple([waveSchema, z.number().int(), pids])),
    // [first, second, shared pids, continues]: first is in the earlier wave.
    links: z.array(z.tuple([index, index, pids, z.boolean()])),
    // The filmstrip's frame in each wave, as a node index.
    main_line: z.array(index.nullable()).length(4),
  })
  .superRefine((network, context) => {
    const reaches = (at: number | null) => at === null || at < network.nodes.length;
    if (
      !reaches(network.anchor) ||
      !network.links.every(([first, second]) => reaches(first) && reaches(second)) ||
      !network.main_line.every(reaches)
    )
      context.addIssue({ code: "custom", message: "The network names a node it does not list." });
  });

export type Network = z.infer<typeof networkSchema>;

export function loadNetwork(wave: number, hhid: number): Promise<Network> {
  return backendJson(`/households/${wave}/${hhid}/network`, networkSchema, { cache: "no-store" });
}

export type Frame =
  | { wave: number; hhid: number; shared: number | null; family: Family; layout: FamilyLayout }
  | { wave: number; hhid: null };

// The filmstrip frames with their family diagrams resolved from the shared
// tables. `residents` is "1" (residents) or "0" (everyone listed).
export async function loadFilmstrip(
  wave: number,
  hhid: number,
  residents: string,
  catalog: Metadata,
): Promise<Frame[]> {
  const wire = await backendJson(
    `/households/${wave}/${hhid}/filmstrip?residents=${encodeURIComponent(residents)}`,
    filmstripSchema,
    { cache: "no-store" },
  );
  return hydrateFilmstrip(wire, catalog);
}

export function hydrateFilmstrip(
  wire: z.infer<typeof filmstripSchema>,
  catalog: Metadata,
): Frame[] {
  const tables = familyTables(catalog, wire.family_tables);
  return wire.frames.map((frame) => {
    if (frame.hhid === null) return { wave: frame.wave, hhid: null };
    const layout = wire.layouts[frame.layout];
    if (!layout) throw new Error(`Invalid family layout reference ${frame.layout}.`);
    return {
      wave: frame.wave,
      hhid: frame.hhid,
      shared: frame.shared,
      family: familyFor(tables, frame.family),
      layout,
    };
  });
}

export type HouseholdCards = { domain: string; cards: ConceptCardData[] };
// What a card needs to know about a curated concept.
export type CardConcept = { key: string; title: string; kind: string; unit: string; note: string };

// The household concepts of `domain` (the API's default domain when null) as
// cards, compared with the households of `cohort` (everyone when null).
export async function loadHouseholdCards(
  wave: number,
  hhid: number,
  domain: string | null,
  concepts: CardConcept[],
  catalog: Metadata,
  cohort: string | null,
): Promise<HouseholdCards> {
  const query = new URLSearchParams();
  if (domain) query.set("domain", domain);
  if (cohort) query.set("cohort", cohort);
  const wire = await backendJson(
    `/households/${wave}/${hhid}/cards${query.size ? `?${query}` : ""}`,
    householdCardsSchema,
    { cache: "no-store" },
  );
  return hydrateCards(wire, concepts, catalog);
}

export function hydrateCards(
  wire: z.infer<typeof householdCardsSchema>,
  concepts: CardConcept[],
  catalog: Metadata,
): HouseholdCards {
  const curated = new Map(concepts.map((concept) => [concept.key, concept]));
  return {
    domain: wire.domain,
    cards: wire.cards.map(({ indicator_id, variable_id, ...card }) => {
      const wired = wire.indicators[indicator_id],
        listed = curated.get(indicator_id),
        concept = wired ?? listed;
      if (!concept) throw new Error(`Unknown concept ${indicator_id}.`);
      // The card formats money by its measure: the wire's own, else the concept's kind.
      const measure = wired?.measure ?? listed?.kind ?? "number";
      return {
        ...card,
        indicator: { title: concept.title, measure, unit: concept.unit, note: concept.note },
        variable: variable_id === null ? null : variableFor(catalog, variable_id),
      };
    }),
  };
}

const domainListSchema = z.array(
  z.object({ id: z.string(), name: z.string(), concepts: z.array(z.string()) }),
);
export type DomainChoice = { id: string; name: string };

// The domains, built-in and the user's, that hold a household concept: a
// curated household concept, or an automatic one from a household module.
export async function householdDomains(
  householdConcepts: ReadonlySet<string>,
  householdModules: readonly string[],
): Promise<DomainChoice[]> {
  const domains = await backendJson("/domains", domainListSchema);
  const isHousehold = (key: string) =>
    householdConcepts.has(key) ||
    householdModules.some((module) => key.startsWith(`${module}.`));
  return domains
    .filter((domain) => domain.concepts.some(isHousehold))
    .map(({ id, name }) => ({ id, name }));
}
