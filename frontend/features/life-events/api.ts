import { z } from "zod";
import { listConcepts } from "@/features/concepts";
import { timelineSchema } from "@/features/people";
import { waveSchema } from "@/lib/api";
import { backendJson } from "@/lib/backend";
import { readScope } from "@/lib/scope";

// The nine curated life events (docs/design/phase6.md §5.1), in the order the
// cohort table lists them. Their titles come from the catalogue.
export const LIFE_EVENTS = [
  "event_birth",
  "event_death",
  "event_marriage",
  "event_separation",
  "event_moved_household",
  "event_job_gained",
  "event_job_lost",
  "event_school_entry",
  "event_school_exit",
] as const;

// Events compare a wave with the one before, so they are shown for these.
export const EVENT_WAVES = [2, 3, 4] as const;
export type EventWave = (typeof EVENT_WAVES)[number];

// `GET /distribution/states` (docs/design/phase6.md §11.3): per concept and
// wave, `[wave, people in the state, people with any state]`.
const waveCountSchema = z
  .tuple([waveSchema, z.number().int().nonnegative(), z.number().int().nonnegative()])
  .refine(([, count, observed]) => count <= observed, {
    message: "A state cannot hold more people than were observed.",
  });
export const stateCountsSchema = z.object({
  state: z.string(),
  size: z.number().int().nonnegative(),
  rows: z.array(z.object({ concept: z.string(), waves: z.array(waveCountSchema) })),
});
export type StateCounts = z.infer<typeof stateCountsSchema>;

export type EventTitles = ReadonlyMap<string, string>;

export type EventCountRow = {
  concept: string;
  title: string;
  // Count and observed per wave 2–4; undefined where the concept is not collected.
  waves: Partial<Record<EventWave, { count: number; observed: number }>>;
};

// People in the state `yes` of each life event, for the selection in `search`:
// its cohort, filters and wave, as `/members` reads them. Rows follow the
// API's order and carry the catalogue's titles.
export async function loadEventCounts(search: URLSearchParams): Promise<EventCountRow[]> {
  const query = new URLSearchParams();
  for (const event of LIFE_EVENTS) query.append("c", event);
  query.set("state", "yes");
  const { cohort } = readScope(search);
  if (cohort) query.set("cohort", cohort);
  const wave = search.get("wave");
  if (wave) query.set("wave", wave);
  for (const text of search.getAll("f")) query.append("f", text);
  const counts = await backendJson(`/distribution/states?${query}`, stateCountsSchema, {
    cache: "no-store",
  });
  const titles = await eventTitles();
  return counts.rows.map(({ concept, waves }) => ({
    concept,
    title: titleOf(titles, concept),
    waves: Object.fromEntries(
      waves.flatMap(([wave, count, observed]) =>
        (EVENT_WAVES as readonly number[]).includes(wave) ? [[wave, { count, observed }]] : [],
      ),
    ),
  }));
}

export type PersonEvents = {
  // The events of each wave 2–4 in which the person's cell is `yes`.
  waves: { wave: EventWave; events: { concept: string; title: string }[] }[];
  // Every event the life_events domain lists, for "How events are defined".
  defined: string[];
};

// The person's life events: the timeline of the `life_events` domain, whose
// `yes` cells are the events that happened. Unlike `loadTimeline`, a missing
// domain is the API's own error, not the not-found page.
export async function loadPersonEvents(pid: string): Promise<PersonEvents> {
  const timeline = await backendJson(
    `/people/${encodeURIComponent(pid)}/timeline?domain=life_events`,
    timelineSchema,
    { cache: "no-store" },
  );
  const titles = await eventTitles(),
    rows = timeline.rows.flatMap((row) => ("cells" in row ? [row] : []));
  return {
    waves: EVENT_WAVES.flatMap((wave) => {
      const events = rows
        .filter((row) => row.cells[wave - 1] === "yes")
        .map((row) => ({ concept: row.concept, title: titleOf(titles, row.concept) }));
      return events.length ? [{ wave, events }] : [];
    }),
    defined: rows.map((row) => titleOf(titles, row.concept)),
  };
}

async function eventTitles(): Promise<EventTitles> {
  return new Map((await listConcepts()).map((concept) => [concept.key, concept.title]));
}

function titleOf(titles: EventTitles, concept: string): string {
  const title = titles.get(concept);
  if (title === undefined) throw new Error(`The catalogue has no concept ${concept}.`);
  return title;
}
