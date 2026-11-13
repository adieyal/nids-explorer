import { z } from "zod";
import { issueSchema, missingReasonSchema, waveSchema } from "@/lib/api";
import { BackendError, backendJson } from "@/lib/backend";
import {
  backendQuery,
  formatAt,
  type At,
  type TrajectoryView,
} from "./params";

// `/trajectories` and `/trajectories/people` (docs/design/phase3.md §4.2, §4.3).
// The PR 0 fixtures in tests/fixtures/trajectories/ parse with these schemas.

const count = z.number().int().nonnegative();
const index = z.number().int().nonnegative();
const bound = z.number().nullable();

export const trajectoryStateSchema = z.object({
  key: z.string(),
  // Absent for the three special states; their labels are in the catalogue.
  label: z.string().optional(),
  kind: z.enum(["value", "other", "missing", "deceased", "no_evidence"]),
  // Binned value states: [low, high] per wave, null for an open side, null for
  // a wave-mode group that is empty in that wave.
  bounds: z.array(z.tuple([bound, bound]).nullable()).optional(),
  // *other: the folded state keys.
  members: z.array(z.string()).optional(),
});

const header = {
  concept: z.string(),
  binning: z.enum(["fixed", "baseline", "wave"]).nullable(),
  baseline_wave: waveSchema,
  size: count,
  filters: z.array(z.string()),
  warnings: z.array(issueSchema),
  states: z.array(trajectoryStateSchema),
  // Per wave, counts per state index; each sums to `size`.
  waves: z.array(
    z.object({
      wave: waveSchema,
      counts: z.array(count),
      missing: z.partialRecord(missingReasonSchema, count),
    }),
  ),
};

export const dotsSchema = z.object({
  ...header,
  // State index per wave 1–4, then the count; largest first.
  dots: z.object({
    paths: z.array(z.tuple([index, index, index, index, count])),
  }),
});

export const matrixSchema = z.object({
  ...header,
  matrix: z.object({
    from: waveSchema,
    to: waveSchema,
    counts: z.array(z.array(count)),
    row_percent: z.array(z.array(z.number().nullable())),
  }),
});

export const sankeySchema = z.object({
  ...header,
  // from_wave, source, target, count; adjacent wave pairs; zeros omitted.
  flows: z.array(z.tuple([waveSchema, index, index, count])),
});

export const peopleSchema = z.object({
  total: count,
  page: z.number().int().positive(),
  pages: z.number().int().positive(),
  // pid, then the state index per wave.
  people: z.array(
    z.tuple([z.number().int(), z.tuple([index, index, index, index])]),
  ),
});

export type TrajectoryState = z.infer<typeof trajectoryStateSchema>;
export type DotsTrajectory = z.infer<typeof dotsSchema>;
export type MatrixTrajectory = z.infer<typeof matrixSchema>;
export type SankeyTrajectory = z.infer<typeof sankeySchema>;
export type TrajectoryPeople = z.infer<typeof peopleSchema>;
// What every view shares: the cohort, the state space and the wave counts.
export type TrajectoryBase = Omit<SankeyTrajectory, "flows">;

export type LoadedTrajectory =
  | { view: "sankey"; data: SankeyTrajectory }
  | { view: "matrix"; data: MatrixTrajectory }
  | { view: "dots"; data: DotsTrajectory };

// The trajectory for the cohort page URL `search` in `view`. `cookie` carries
// the saved cohort.
export async function loadTrajectory(
  search: URLSearchParams,
  view: TrajectoryView,
  matrix: { from: number | null; to: number | null },
  cookie: string,
): Promise<LoadedTrajectory> {
  const query = backendQuery(search);
  query.set("view", view);
  if (view === "matrix") {
    if (matrix.from !== null) query.set("from", String(matrix.from));
    if (matrix.to !== null) query.set("to", String(matrix.to));
  }
  const path = `/trajectories?${query}`,
    init = { cache: "no-store" } as const;
  switch (view) {
    case "sankey":
      return { view, data: await backendJson(path, sankeySchema, init, cookie) };
    case "matrix":
      return { view, data: await backendJson(path, matrixSchema, init, cookie) };
    case "dots":
      return { view, data: await backendJson(path, dotsSchema, init, cookie) };
  }
}

// One page of the people at the `at` selection (or the one person `pid`).
export async function loadPeople(
  search: URLSearchParams,
  selection: { at: At[]; pid: number | null; page: number },
  cookie: string,
): Promise<TrajectoryPeople> {
  const query = backendQuery(search);
  for (const at of selection.at) query.append("at", formatAt(at));
  if (selection.pid !== null) query.set("pid", String(selection.pid));
  if (selection.page > 1) query.set("page", String(selection.page));
  return backendJson(
    `/trajectories/people?${query}`,
    peopleSchema,
    { cache: "no-store" },
    cookie,
  );
}

// The CSV of every cohort member's state in every wave, through the /api
// rewrite so the browser downloads it with its cookies.
export function exportHref(search: URLSearchParams): string {
  return `/api/trajectories.csv?${backendQuery(search)}`;
}

const titleSchema = z.object({ title: z.string() });

// A concept's title, curated or automatic. An unknown concept is shown by its
// key; the trajectory request reports it as an error beside it.
export async function conceptTitle(key: string): Promise<string> {
  try {
    return (await backendJson(`/concepts/${encodeURIComponent(key)}`, titleSchema)).title;
  } catch (error) {
    if (error instanceof BackendError && error.status === 404) return key;
    throw error;
  }
}
