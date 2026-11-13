import { z } from "zod";

export const waveSchema = z.number().int().min(1).max(4);
export const moduleSchema = z.enum([
  "individual_derived",
  "adult",
  "child",
  "proxy",
  "admin",
  "household_membership",
  "household_derived",
  "household_questionnaire",
  "link",
]);
// Why a concept value is missing; in the order the backend defines them.
export const missingReasonSchema = z.enum([
  "not_collected",
  "no_record",
  "missing_code",
  "out_of_range",
  "unmapped",
]);
export type MissingReason = z.infer<typeof missingReasonSchema>;
export const MISSING_REASON_LABELS: Record<MissingReason, string> = {
  not_collected: "not collected",
  no_record: "no record",
  missing_code: "missing code",
  out_of_range: "out of range",
  unmapped: "unmapped code",
};
export const domainSchema = z.enum([
  "education",
  "family",
  "work",
  "finances",
  "health",
  "housing",
]);
// A built-in domain (its id is its key) or a user domain (`user-<n>`): a
// named, ordered list of concept keys.
export const domainEntrySchema = z.object({
  id: z.string(),
  name: z.string(),
  builtin: z.boolean(),
  based_on: domainSchema.nullable(),
  concepts: z.array(z.string()),
});
export type DomainEntry = z.infer<typeof domainEntrySchema>;
export const stateSchema = z.enum([
  "employed",
  "unemployed",
  "inactive",
  "deceased",
  "not_recorded",
  "no_evidence",
]);
const nullableNumber = z.number().nullable();
const textMap = z.record(z.string(), z.string());
export const filtersSchema = z.object({
  wave: waveSchema,
  gender: z.enum(["all", "1", "2", "unknown"]),
  employment: z.enum(["all", "0", "1", "2", "3", "unemployed", "unknown"]),
  outcome: z.string(),
  age_min: nullableNumber,
  age_max: nullableNumber,
  size_min: nullableNumber,
  size_max: nullableNumber,
  income_min: nullableNumber,
  income_max: nullableNumber,
});
// A problem with one filter, named by its concept key; null when the filter
// is too malformed to name one.
export const issueSchema = z.object({
  concept: z.string().nullable(),
  message: z.string(),
});
export type Issue = z.infer<typeof issueSchema>;
// The filters the backend applied, as canonical `f=` texts, and its warnings.
const predicateSchema = z.object({
  filters: z.array(z.string()),
  warnings: z.array(issueSchema),
});
export type Predicate = z.infer<typeof predicateSchema>;
const savedSchema = z.object({
  identifier: z.string(),
  name: z.string(),
  baseline: filtersSchema,
  count: z.number(),
  created: z.string(),
});
export const metaSchema = z.object({
  active_cohort: savedSchema.nullable(),
  saved_cohorts: z.array(savedSchema),
  modules: z.record(moduleSchema, z.string()),
  person_modules: z.array(moduleSchema),
  household_modules: z.array(moduleSchema),
});
const relationshipSchema = z.object({
  pid: nullableNumber,
  label: z.string(),
  indexed: z.boolean(),
});
export const personSchema = z.object({
  pid: z.number(),
  age: nullableNumber,
  gender: z.string(),
  education: z.string(),
  employment: z.string(),
  hhid: nullableNumber,
  outcome: z.string(),
  household_size: nullableNumber,
  household_income: nullableNumber,
});
const observationSchema = z.object({
  wave: waveSchema,
  person: personSchema.nullable(),
  questionnaire: z.string(),
  income_source: z.string(),
  mother: relationshipSchema,
  father: relationshipSchema,
});
export const variableSchema = z.object({
  wave: waveSchema,
  module: z.string(),
  name: z.string(),
  source_name: z.string(),
  label: z.string(),
  source: z.string(),
  codes: textMap,
});
const fieldSchema = z.object({
  variable: variableSchema,
  value: z.string(),
  raw: z.string(),
});
const familyNodeSchema = z.object({
  pid: z.number(),
  age: nullableNumber,
  gender: z.string(),
  residency: z.string(),
  head_role: z.string(),
  marital_status: z.string(),
  in_roster: z.boolean(),
  in_selection: z.boolean(),
  indexed: z.boolean(),
});
const readingSchema = z.object({
  person: z.number(),
  field: z.string(),
  raw: z.string(),
  relationship: relationshipSchema,
});
export const familySchema = z.object({
  nodes: z.array(familyNodeSchema),
  links: z.array(
    z.object({
      source: z.number(),
      target: z.number(),
      kind: z.enum([
        "mother",
        "father",
        "married",
        "cohabiting",
        "partner",
        "head",
      ]),
      label: z.string(),
      evidence: z.array(readingSchema),
      generations: nullableNumber,
    }),
  ),
  readings: z.array(readingSchema),
  notes: z.array(z.string()),
});
export const familyLayoutSchema = z.object({
  width: z.number(),
  height: z.number(),
  transform: z.string(),
  nodes: z.array(
    z.object({
      pid: z.number(),
      x: z.number(),
      y: z.number(),
      width: z.number(),
      height: z.number(),
    }),
  ),
  links: z.array(
    z.object({
      kind: z.enum([
        "mother",
        "father",
        "married",
        "cohabiting",
        "partner",
        "head",
      ]),
      source: z.number(),
      target: z.number(),
      path: z.string(),
      label_x: nullableNumber,
      label_y: nullableNumber,
    }),
  ),
});
export type FamilyLayout = z.infer<typeof familyLayoutSchema>;
const associationSchema = z.object({
  wave: waveSchema,
  hhid: z.number(),
  in_roster: z.boolean(),
  resident: z.boolean().nullable(),
  residency: z.string(),
  relationship: z.string(),
  link_file: z.boolean(),
  available: z.boolean(),
  roster_count: z.number(),
  resident_count: z.number(),
});
const householdWaveSchema = z.object({
  wave: waveSchema,
  outcome: z.string(),
  has_evidence: z.boolean(),
  households: z.array(associationSchema),
});
const chartSchema = z.object({
  title: z.string(),
  denominator: z.number(),
  unit: z.string(),
  missing: z.number(),
  bars: z.array(
    z.object({
      label: z.string(),
      count: z.number(),
      // The complete `f=` list of the bar's drill-down.
      filters: z.array(z.string()),
      // The legacy drill-down; the backend always sends null.
      changes: z.null(),
    }),
  ),
});
export const indicatorSchema = z.object({
  indicator: z.object({
    title: z.string(),
    unit: z.string(),
    note: z.string(),
  }),
  variable: variableSchema.nullable(),
  value: z.string(),
  raw: z.string(),
  available: z.boolean(),
  population: z.string(),
  total: z.number(),
  excluded: z.number(),
  numeric: z
    .object({
      count: z.number(),
      percentile: nullableNumber,
      below: z.number(),
      equal: z.number(),
      above: z.number(),
      median: nullableNumber,
    })
    .nullable(),
  categories: z.array(
    z.object({
      label: z.string(),
      count: z.number(),
      percent: z.number(),
      current: z.boolean(),
    }),
  ),
  same_percent: nullableNumber,
  median_display: z.string(),
  explanation: z.string(),
});
const cohortObservationSchema = z.object({
  pid: z.number(),
  wave: waveSchema,
  state: stateSchema,
  employment_label: z.string(),
  outcome: z.string(),
  age: nullableNumber,
  gender: z.string(),
  hhid: nullableNumber,
});
export const trajectoriesSchema = z.object({
  waves: z.array(waveSchema),
  states: z.array(stateSchema),
  people: z.array(z.object({ pid: z.number(), states: z.array(stateSchema) })),
});
const snapshotSchema = z.object({
  wave: waveSchema,
  states: z.array(
    z.object({ state: stateSchema, count: z.number(), percent: z.number() }),
  ),
  strict_unemployed: z.number(),
  discouraged: z.number(),
  missing_reasons: z.array(z.object({ label: z.string(), count: z.number() })),
});
const base = { filters: filtersSchema };
const fields = {
  selected_module: moduleSchema,
  field_search: z.string(),
  module_exists: z.boolean(),
  fields: z.array(fieldSchema),
};
export const pageSchema = z.discriminatedUnion("page", [
  z.object({
    page: z.literal("overview"),
    meta: metaSchema,
    data: z.object({
      ...base,
      predicate: predicateSchema,
      sort: z.enum(["pid", "age", "income"]),
      summary: z.object({
        total: z.number(),
        interviewed: z.number(),
        households: z.number(),
        resident_people: z.number(),
        charts: z.array(chartSchema),
      }),
      people: z.array(personSchema),
      page: z.number(),
      pages: z.number(),
      coverage: z.array(z.tuple([waveSchema, z.number(), z.number()])),
      outcome_labels: textMap,
    }),
  }),
  z.object({
    page: z.literal("person"),
    meta: metaSchema,
    data: z.object({
      ...base,
      ...fields,
      pid: z.number(),
      history: z.array(observationSchema),
      current: observationSchema,
      memberships: z.array(
        z.tuple([waveSchema, z.number(), z.string(), z.string()]),
      ),
      roster_hhid: nullableNumber,
      from_household: nullableNumber,
      from_wave: nullableNumber,
      from_residents: z.string().nullable(),
      domains: z.record(
        domainSchema,
        z.object({ title: z.string(), description: z.string() }),
      ),
      selected_domain: z.string(),
      domain_tabs: z.array(domainEntrySchema),
      // The selected domain's card titles, keyed like `indicator_id`.
      domain_indicators: z.record(z.string(), indicatorSchema.shape.indicator),
      context_hhid: nullableNumber,
      context_source: z.string(),
      indicator_cards: z.array(indicatorSchema),
      cohort_back: z.string().nullable(),
      navigation_context: textMap,
    }),
  }),
  z.object({
    page: z.literal("person_households"),
    meta: metaSchema,
    data: z.object({
      ...base,
      pid: z.number(),
      history: z.array(householdWaveSchema),
      snapshots: z.array(
        z.object({
          wave: waveSchema,
          hhid: z.number(),
          residents: z.enum(["0", "1"]),
          family: familySchema,
          layout: familyLayoutSchema,
        }),
      ),
      navigation_context: textMap,
    }),
  }),
  z.object({
    page: z.literal("household"),
    meta: metaSchema,
    data: z.object({
      ...base,
      ...fields,
      wave: waveSchema,
      hhid: z.number(),
      record: z.tuple([nullableNumber, nullableNumber, z.string()]),
      members: z.array(
        z.object({
          pid: z.number(),
          residency: z.string(),
          relationship: z.string(),
          gender: z.string(),
          age: nullableNumber,
          resident: z.boolean(),
          partner: relationshipSchema,
        }),
      ),
      total_members: z.number(),
      resident_count: z.number(),
      residency: z.enum(["0", "1"]),
      family: familySchema,
      layout: familyLayoutSchema,
      transitions: z.array(
        z.object({
          from_wave: waveSchema,
          from_hhid: z.number(),
          to_wave: waveSchema,
          to_hhid: z.number(),
          shared: z.number(),
          origin_size: z.number(),
          destination_size: z.number(),
          people: z.array(z.number()),
        }),
      ),
    }),
  }),
  z.object({
    page: z.literal("cohort"),
    meta: metaSchema,
    data: z.object({
      ...base,
      history: z.object({
        baseline_wave: waveSchema,
        size: z.number(),
        snapshots: z.array(snapshotSchema),
      }),
      selected: snapshotSchema,
      follow_wave: waveSchema,
      selected_state: stateSchema.nullable(),
      state_labels: z.record(stateSchema, z.string()),
      conditions: z.array(z.string()),
      predicate: predicateSchema,
      records: z.array(cohortObservationSchema),
      record_count: z.number(),
      page: z.number(),
      pages: z.number(),
      trajectory_data: trajectoriesSchema,
    }),
  }),
  z.object({
    page: z.literal("variables"),
    meta: metaSchema,
    data: z.object({
      ...base,
      search: z.string(),
      catalog_wave: z.string(),
      selected_module: z.string(),
      records: z.array(variableSchema),
      total: z.number(),
      page: z.number(),
      pages: z.number(),
    }),
  }),
  z.object({
    page: z.literal("saved_cohorts"),
    meta: metaSchema,
    data: z.object(base),
  }),
]);
export type Page = z.infer<typeof pageSchema>;
export type Meta = z.infer<typeof metaSchema>;
export type Filters = z.infer<typeof filtersSchema>;
export type Family = z.infer<typeof familySchema>;
export type Field = z.infer<typeof fieldSchema>;
export type Person = z.infer<typeof personSchema>;
export type State = z.infer<typeof stateSchema>;
export type Trajectories = z.infer<typeof trajectoriesSchema>;
export type View<K extends Page["page"]> = Extract<Page, { page: K }>;
export type Changes = Readonly<Record<string, string | number | null>>;
export function href(
  path: string,
  params: URLSearchParams,
  changes: Changes = {},
) {
  const query = new URLSearchParams(params);
  for (const [key, value] of Object.entries(changes)) {
    if (value === null) query.delete(key);
    else query.set(key, String(value));
  }
  return path + (query.size ? "?" + query.toString() : "");
}
export function filterQuery(filters: Filters) {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(filters))
    if (value !== null) params.set(key, String(value));
  return params;
}
const errorSchema = z.object({
  error: z.object({ status: z.number(), message: z.string() }),
});
// Invalid filters answer 400 with one issue per offending filter.
const issuesSchema = z.object({ issues: z.array(issueSchema) });
export class RequestError extends Error {
  constructor(
    message: string,
    readonly issues: Issue[],
  ) {
    super(message);
    this.name = "RequestError";
  }
}
export async function jsonRequest(
  url: string,
  init: RequestInit = {},
): Promise<unknown> {
  const response = await fetch(url, {
    ...init,
    headers: { ...init.headers, Accept: "application/json" },
  });
  const value: unknown = await response.json();
  if (!response.ok) {
    const error = errorSchema.safeParse(value),
      issues = issuesSchema.safeParse(value);
    throw new RequestError(
      error.success
        ? error.data.error.message
        : `Request failed (${response.status})`,
      issues.success ? issues.data.issues : [],
    );
  }
  return value;
}
export async function mutate(url: string, form: FormData) {
  const body = new URLSearchParams();
  for (const [key, value] of form)
    if (typeof value === "string") body.append(key, value);
  const result = z
    .object({ redirect: z.string().startsWith("/") })
    .parse(await jsonRequest("/api" + url, { method: "POST", body }));
  return result.redirect;
}
export const suggestionsSchema = z.array(
  z.object({ identifier: z.number(), detail: z.string() }),
);
export const textSuggestionsSchema = z.array(
  z.object({ value: z.string(), label: z.string() }),
);
