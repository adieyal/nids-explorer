import { z } from "zod";
import {
  domainSchema,
  familyLayoutSchema,
  familySchema,
  filtersSchema,
  indicatorSchema,
  jsonRequest,
  metaSchema,
  moduleSchema,
  pageSchema,
  stateSchema,
  variableSchema,
  waveSchema,
  type Family,
  type Page,
} from "./api";

const textMap = z.record(z.string(), z.string());
export const metadataSchema = z
  .object({
    version: z.string(),
    variables: z.record(
      z.string(),
      variableSchema.omit({ source: true, codes: true }).extend({
        source_id: z.number().int().nonnegative(),
        codebook_id: z.number().int().nonnegative(),
      }),
    ),
    sources: z.array(z.string()),
    codebooks: z.array(textMap),
    indicators: z.record(z.string(), indicatorSchema.shape.indicator),
    domains: z.record(
      domainSchema,
      z.object({
        title: z.string(),
        description: z.string(),
        indicators: z.array(z.string()),
      }),
    ),
    modules: z.record(moduleSchema, z.string()),
    person_modules: z.array(moduleSchema),
    household_modules: z.array(moduleSchema),
    states: z.array(stateSchema),
    state_labels: z.record(stateSchema, z.string()),
    outcome_labels: z.record(z.string(), textMap),
    coverage: z.array(z.tuple([waveSchema, z.number(), z.number()])),
  })
  .transform((catalog) => ({
    ...catalog,
    variables: Object.fromEntries(
      Object.entries(catalog.variables).map(([id, variable]) => [
        id,
        {
          wave: variable.wave,
          module: variable.module,
          name: variable.name,
          source_name: variable.source_name,
          label: variable.label,
          source: entry(catalog.sources, variable.source_id, "source"),
          codes: entry(catalog.codebooks, variable.codebook_id, "codebook"),
        },
      ]),
    ),
  }));
export const sessionSchema = metaSchema
  .pick({ active_cohort: true, saved_cohorts: true })
  .extend({ revision: z.string() });
export type Metadata = z.infer<typeof metadataSchema>;
export type Session = z.infer<typeof sessionSchema>;
const fieldValueSchema = z.object({
  variable_id: z.string(),
  value: z.string(),
});
const cardSchema = indicatorSchema
  .omit({ indicator: true, variable: true })
  .extend({ indicator_id: z.string(), variable_id: z.string().nullable() });
const readingSchema = z.union([
  z.object({
    person: z.number(),
    variable_id: z.string(),
    value: z.string(),
    relationship: familySchema.shape.readings.element.shape.relationship,
  }),
  z.object({
    person: z.number(),
    variable_id: z.null(),
    field: z.string(),
    value: z.string(),
    relationship: familySchema.shape.readings.element.shape.relationship,
  }),
]);
const index = z.number().int().nonnegative();
const linkSchema = familySchema.shape.links.element
  .omit({ evidence: true })
  .extend({ evidence: z.array(index) });
const tablesSchema = z.object({
  nodes: familySchema.shape.nodes,
  readings: z.array(readingSchema),
  links: z.array(linkSchema),
});
const familyRefSchema = z.object({
  nodes: z.array(index),
  links: z.array(index),
  readings: z.array(index),
  notes: z.array(z.string()),
});
const envelope = {
  metadata_version: z.string(),
  active_cohort_id: z.string().nullable(),
  session_revision: z.string(),
};
const overviewData = pageSchema.options[0].shape.data;
const personData = pageSchema.options[1].shape.data;
const storyData = pageSchema.options[2].shape.data;
const householdData = pageSchema.options[3].shape.data;
const cohortData = pageSchema.options[4].shape.data;
const variablesData = pageSchema.options[5].shape.data;
export const wirePageSchema = z.discriminatedUnion("page", [
  z.object({
    ...envelope,
    page: z.literal("overview"),
    data: overviewData.omit({ coverage: true, outcome_labels: true }),
  }),
  z.object({
    ...envelope,
    page: z.literal("person"),
    data: personData
      .omit({
        current: true,
        domains: true,
        from_household: true,
        from_wave: true,
        from_residents: true,
        fields: true,
        indicator_cards: true,
      })
      .extend({
        fields: z.array(fieldValueSchema),
        indicator_cards: z.array(cardSchema),
      }),
  }),
  z.object({
    ...envelope,
    page: z.literal("person_households"),
    data: storyData.omit({ snapshots: true }).extend({
      family_tables: tablesSchema,
      layouts: z.array(familyLayoutSchema),
      snapshots: z.array(
        z.object({
          wave: waveSchema,
          hhid: z.number(),
          residents: z.enum(["0", "1"]),
          family: familyRefSchema,
          layout: index,
        }),
      ),
    }),
  }),
  z.object({
    ...envelope,
    page: z.literal("household"),
    data: householdData.omit({ family: true, fields: true }).extend({
      family_tables: tablesSchema,
      family: familyRefSchema,
      fields: z.array(fieldValueSchema),
    }),
  }),
  z.object({
    ...envelope,
    page: z.literal("cohort"),
    data: cohortData
      .omit({ selected: true, state_labels: true, trajectory_data: true })
      .extend({
        trajectory_data: z.object({
          waves: z.array(waveSchema),
          people: z.array(z.tuple([z.number(), z.array(index)])),
        }),
      }),
  }),
  z.object({
    ...envelope,
    page: z.literal("variables"),
    data: variablesData
      .omit({ records: true })
      .extend({ records: z.array(z.string()) }),
  }),
  z.object({
    ...envelope,
    page: z.literal("saved_cohorts"),
    data: z.object({ filters: filtersSchema }),
  }),
]);
type WirePage = z.infer<typeof wirePageSchema>;
const catalogs = new Map<string, Promise<Metadata>>();
let sessionRequest: { key: string; value: Promise<Session> } | null = null;

async function metadataFor(version: string): Promise<Metadata> {
  let pending = catalogs.get(version);
  if (!pending) {
    pending = jsonRequest(`/api/metadata/${encodeURIComponent(version)}`, {
      cache: "force-cache",
    })
      .then((value) => {
        const catalog = metadataSchema.parse(value);
        if (catalog.version !== version)
          throw new Error(
            "Survey metadata version does not match the response. Reload this page.",
          );
        return catalog;
      })
      .catch((error) => {
        catalogs.delete(version);
        throw error;
      });
    catalogs.set(version, pending);
    // HTTP cache retains other versions; keep the current app's catalog in memory.
    for (const key of catalogs.keys())
      if (key !== version) catalogs.delete(key);
  }
  return pending;
}
async function sessionFor(
  activeId: string | null,
  revision: string,
): Promise<Session> {
  const key = `${revision}:${activeId ?? ""}`;
  if (sessionRequest?.key !== key) {
    const value = jsonRequest("/api/session")
      .then((value) => {
        const session = sessionSchema.parse(value);
        if (
          (session.active_cohort?.identifier ?? null) !== activeId ||
          session.revision !== revision
        )
          throw new Error(
            "The active cohort changed while loading. Try this selection again.",
          );
        return session;
      })
      .catch((error) => {
        if (sessionRequest?.key === key) sessionRequest = null;
        throw error;
      });
    sessionRequest = { key, value };
  }
  return sessionRequest.value;
}
function variableFor(catalog: Metadata, id: string) {
  const variable = catalog.variables[id];
  if (!variable)
    throw new Error(
      `Unknown survey variable ${id}. Reload to refresh the metadata.`,
    );
  return variable;
}
function fieldFor(catalog: Metadata, field: z.infer<typeof fieldValueSchema>) {
  const variable = variableFor(catalog, field.variable_id);
  return {
    variable,
    raw: field.value,
    value: variable.codes[field.value] ?? field.value,
  };
}
function entry<T>(values: ReadonlyArray<T>, position: number, name: string): T {
  const value = values.at(position);
  if (value === undefined)
    throw new Error(`Invalid ${name} reference ${position}.`);
  return value;
}
function familyTables(catalog: Metadata, tables: z.infer<typeof tablesSchema>) {
  const readings = tables.readings.map((reading) => {
    if (reading.variable_id === null)
      return {
        person: reading.person,
        field: reading.field,
        raw: reading.value,
        relationship: reading.relationship,
      };
    const variable = variableFor(catalog, reading.variable_id);
    return {
      person: reading.person,
      field: `${variable.module}.${variable.name}`,
      raw: reading.value,
      relationship: reading.relationship,
    };
  });
  const links = tables.links.map((link) => ({
    ...link,
    evidence: link.evidence.map((position) =>
      entry(readings, position, "family evidence"),
    ),
  }));
  return { nodes: tables.nodes, readings, links };
}
function familyFor(
  tables: ReturnType<typeof familyTables>,
  ref: z.infer<typeof familyRefSchema>,
): Family {
  return {
    nodes: ref.nodes.map((position) =>
      entry(tables.nodes, position, "family node"),
    ),
    readings: ref.readings.map((position) =>
      entry(tables.readings, position, "family reading"),
    ),
    links: ref.links.map((position) =>
      entry(tables.links, position, "family link"),
    ),
    notes: ref.notes,
  };
}
export function hydrate(wire: WirePage, catalog: Metadata, session: Session): Page {
  const meta = {
    ...session,
    modules: catalog.modules,
    person_modules: catalog.person_modules,
    household_modules: catalog.household_modules,
  };
  switch (wire.page) {
    case "overview":
      return pageSchema.parse({
        ...wire,
        meta,
        data: {
          ...wire.data,
          coverage: catalog.coverage,
          outcome_labels:
            catalog.outcome_labels[String(wire.data.filters.wave)],
        },
      });
    case "person": {
      const data = wire.data,
        current = data.history.find((item) => item.wave === data.filters.wave);
      if (!current)
        throw new Error(
          "The selected person wave is missing from its history.",
        );
      const navigation = data.navigation_context;
      return pageSchema.parse({
        ...wire,
        meta,
        data: {
          ...data,
          current,
          domains: catalog.domains,
          from_household: navigation.from_household
            ? Number(navigation.from_household)
            : null,
          from_wave: navigation.from_wave ? Number(navigation.from_wave) : null,
          from_residents: navigation.from_residents ?? null,
          fields: data.fields.map((field) => fieldFor(catalog, field)),
          indicator_cards: data.indicator_cards.map((card) => {
            const indicator = data.domain_indicators[card.indicator_id];
            if (!indicator)
              throw new Error(`Unknown indicator ${card.indicator_id}.`);
            return {
              ...card,
              indicator,
              variable:
                card.variable_id === null
                  ? null
                  : variableFor(catalog, card.variable_id),
            };
          }),
        },
      });
    }
    case "person_households": {
      const tables = familyTables(catalog, wire.data.family_tables);
      return pageSchema.parse({
        ...wire,
        meta,
        data: {
          ...wire.data,
          snapshots: wire.data.snapshots.map((snapshot) => ({
            ...snapshot,
            family: familyFor(tables, snapshot.family),
            layout: entry(wire.data.layouts, snapshot.layout, "family layout"),
          })),
        },
      });
    }
    case "household": {
      const tables = familyTables(catalog, wire.data.family_tables);
      return pageSchema.parse({
        ...wire,
        meta,
        data: {
          ...wire.data,
          family: familyFor(tables, wire.data.family),
          fields: wire.data.fields.map((field) => fieldFor(catalog, field)),
        },
      });
    }
    case "cohort": {
      const data = wire.data,
        selected = data.history.snapshots.find(
          (snapshot) => snapshot.wave === data.follow_wave,
        );
      if (!selected)
        throw new Error(
          "The selected cohort wave is missing from its history.",
        );
      return pageSchema.parse({
        ...wire,
        meta,
        data: {
          ...data,
          selected,
          state_labels: catalog.state_labels,
          trajectory_data: {
            waves: data.trajectory_data.waves,
            states: catalog.states,
            people: data.trajectory_data.people.map(([pid, states]) => ({
              pid,
              states: states.map((position) =>
                entry(catalog.states, position, "employment state"),
              ),
            })),
          },
        },
      });
    }
    case "variables":
      return pageSchema.parse({
        ...wire,
        meta,
        data: {
          ...wire.data,
          records: wire.data.records.map((id) => variableFor(catalog, id)),
        },
      });
    case "saved_cohorts":
      return pageSchema.parse({ ...wire, meta });
  }
}
export async function pageRequest(
  url: string,
  init: RequestInit = {},
): Promise<Page> {
  const wire = wirePageSchema.parse(await jsonRequest(url, init));
  const [catalog, session] = await Promise.all([
    metadataFor(wire.metadata_version),
    sessionFor(wire.active_cohort_id, wire.session_revision),
  ]);
  if (init.signal?.aborted)
    throw new DOMException("Request cancelled", "AbortError");
  return hydrate(wire, catalog, session);
}
const suggestionResponse = z.object({
  metadata_version: z.string(),
  variables: z.array(z.string()),
});
export async function searchSuggestions(
  url: string,
  scope: "variables" | "fields",
  init: RequestInit = {},
) {
  const result = suggestionResponse.parse(await jsonRequest(url, init)),
    catalog = await metadataFor(result.metadata_version);
  if (init.signal?.aborted)
    throw new DOMException("Request cancelled", "AbortError");
  return result.variables.map((id) => {
    const variable = variableFor(catalog, id);
    return {
      value: scope === "fields" ? variable.name : variable.source_name,
      label: variable.label,
    };
  });
}
