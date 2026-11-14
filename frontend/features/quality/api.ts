import { z } from "zod";
import { timelineCellSchema, waveSchema } from "@/lib/api";
import { backendJson } from "@/lib/backend";
import { readCatalogue, type Metadata } from "@/lib/protocol";
import { COHORT } from "@/lib/scope";

// The data-quality routes (docs/design/phase7.md §4.4). The P7-0 fixtures,
// tests/fixtures/phase7/quality.json and quality_people.json, parse with these
// schemas, and tests/fixtures/phase7/timeline_flags.json with
// `personFlagSchema`.

const count = z.number().int().nonnegative();
const pair = z.tuple([waveSchema, waveSchema]);

// `GET /quality`: how many people each flag raised in the scope, of those with
// two or more readings to compare. Unweighted people, always.
export const qualitySchema = z.object({
  size: count,
  flags: z.array(z.object({ key: z.string(), flagged: count, checked: count })),
});

// `GET /quality/<key>/people`: 40 flagged people a page, ascending person ID,
// each with the pairs of waves that disagree.
export const flagPeopleSchema = z.object({
  key: z.string(),
  total: count,
  page: z.number().int().min(1),
  pages: z.number().int().min(1),
  people: z.array(z.tuple([z.number().int(), z.array(pair)])),
});

// A flag on `GET /people/<pid>/timeline`: the offending pairs, and the
// concept's reading in each wave in the timeline's cell encoding.
export const personFlagSchema = z.object({
  key: z.string(),
  concept: z.string(),
  pairs: z.array(pair).min(1),
  cells: z.array(timelineCellSchema).length(4),
});

export type Quality = z.infer<typeof qualitySchema>;
export type FlagPeople = z.infer<typeof flagPeopleSchema>;
export type FlagDefinition = Metadata["quality_flags"][number];
// A person's flag with its definition's title and rule text.
export type RaisedFlag = z.infer<typeof personFlagSchema> &
  Pick<FlagDefinition, "title" | "rule">;

// The scope parameters the routes read: the wave, the cohort and the filters.
function scopeParams(search: URLSearchParams): URLSearchParams {
  const query = new URLSearchParams();
  for (const name of ["wave", COHORT]) {
    const value = search.get(name);
    if (value !== null) query.set(name, value);
  }
  for (const text of search.getAll("f")) query.append("f", text);
  return query;
}

// The flag definitions in the catalogue.
export async function loadFlagDefinitions(): Promise<FlagDefinition[]> {
  return (await readCatalogue()).quality_flags;
}

// The flag counts for the scope the page URL `search` names.
export async function loadQuality(search: URLSearchParams): Promise<Quality> {
  return backendJson(`/quality?${scopeParams(search)}`, qualitySchema, {
    cache: "no-store",
  });
}

// One page of the people a flag raised in the scope of `search`; `page` is the
// 1-based page, as the API reads it.
export async function loadFlagPeople(
  search: URLSearchParams,
  key: string,
  page: number,
): Promise<FlagPeople> {
  const query = scopeParams(search);
  if (page !== 1) query.set("page", String(page));
  return backendJson(
    `/quality/${encodeURIComponent(key)}/people?${query}`,
    flagPeopleSchema,
    { cache: "no-store" },
  );
}

// A person's flags with their definitions' titles and rules. A flag the
// catalogue does not define is an error, as for a variable.
export function raiseFlags(
  definitions: readonly FlagDefinition[],
  flags: readonly z.infer<typeof personFlagSchema>[],
): RaisedFlag[] {
  return flags.map((flag) => {
    const definition = definitions.find((item) => item.key === flag.key);
    if (!definition)
      throw new Error(`Unknown data check ${flag.key}. Reload to refresh the metadata.`);
    return { ...flag, title: definition.title, rule: definition.rule };
  });
}
