import { z } from "zod";
import {
  compareSchema,
  issueSchema,
  missingReasonSchema,
  waveSchema,
  weightingSchema,
  type CohortRef,
} from "@/lib/api";
import { BackendError, backendJson } from "@/lib/backend";
import {
  backendQuery,
  formatAt,
  type At,
  type TrajectoryView,
} from "./params";

// `/trajectories` and `/trajectories/people` (docs/design/phase3.md §4.2, §4.3).
// The PR 0 fixtures in tests/fixtures/trajectories/ parse with these schemas,
// and the weighted ones in tests/fixtures/phase7/ (docs/design/phase7.md §2.5):
// weighted, `size` and the counts are estimates, `n` beside each is the
// unweighted number of people, and `weighting` says how they were made.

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
  n: count.optional(),
  weighting: weightingSchema.nullish(),
  filters: z.array(z.string()),
  warnings: z.array(issueSchema),
  states: z.array(trajectoryStateSchema),
  // Per wave, counts per state index; each sums to `size`.
  waves: z.array(
    z.object({
      wave: waveSchema,
      counts: z.array(count),
      n: z.array(count).optional(),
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
    n: z.array(z.array(count)).optional(),
    row_percent: z.array(z.array(z.number().nullable())),
  }),
});

export const sankeySchema = z.object({
  ...header,
  // from_wave, source, target, count, and weighted, the unweighted n; adjacent
  // wave pairs; zeros omitted.
  flows: z.array(z.tuple([waveSchema, index, index, count, count.optional()])),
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

// With `vs=`, the compared cohort's trajectory on the same state space: side
// A's axis (concept, binning, baseline, states, filters, warnings) with side
// B's size, wave counts and view block (docs/design/phase4.md §5.3).
export type Versus<T> = { a: CohortRef | null; b: CohortRef; data: T };

export type LoadedTrajectory =
  | { view: "sankey"; data: SankeyTrajectory; versus: Versus<SankeyTrajectory> | null }
  | { view: "matrix"; data: MatrixTrajectory; versus: Versus<MatrixTrajectory> | null }
  | { view: "dots"; data: DotsTrajectory; versus: Versus<DotsTrajectory> | null };

// A view's schema with the compare envelope: side B's size, waves and `block`.
function compared<S extends z.ZodRawShape, B extends z.ZodRawShape>(
  schema: z.ZodObject<S>,
  block: B,
) {
  return schema.extend({
    compare: compareSchema(
      z.object({ size: header.size, n: header.n, waves: header.waves, ...block }),
    ).optional(),
  });
}
const comparedSankey = compared(sankeySchema, { flows: sankeySchema.shape.flows });
const comparedMatrix = compared(matrixSchema, { matrix: matrixSchema.shape.matrix });
const comparedDots = compared(dotsSchema, { dots: dotsSchema.shape.dots });

// Side A's trajectory, and side B's on A's axis when compared.
type Envelope = { a: CohortRef | null; b: CohortRef; b_side: object };
function split<T extends { compare?: Envelope }>(
  value: T,
): {
  data: Omit<T, "compare">;
  versus: Versus<Omit<T, "compare"> & NonNullable<T["compare"]>["b_side"]> | null;
} {
  const { compare, ...data } = value;
  return {
    data,
    versus: compare ? { a: compare.a, b: compare.b, data: { ...data, ...compare.b_side } } : null,
  };
}

// The trajectory for the cohort page URL `search` (whose query carries the
// cohort scope and the compared cohort) in `view`.
export async function loadTrajectory(
  search: URLSearchParams,
  view: TrajectoryView,
  matrix: { from: number | null; to: number | null },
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
      return { view, ...split(await backendJson(path, comparedSankey, init)) };
    case "matrix":
      return { view, ...split(await backendJson(path, comparedMatrix, init)) };
    case "dots":
      return { view, ...split(await backendJson(path, comparedDots, init)) };
  }
}

// One page of the people at the `at` selection (or the one person `pid`).
export async function loadPeople(
  search: URLSearchParams,
  selection: { at: At[]; pid: number | null; page: number },
): Promise<TrajectoryPeople> {
  const query = backendQuery(search);
  for (const at of selection.at) query.append("at", formatAt(at));
  if (selection.pid !== null) query.set("pid", String(selection.pid));
  if (selection.page > 1) query.set("page", String(selection.page));
  return backendJson(
    `/trajectories/people?${query}`,
    peopleSchema,
    { cache: "no-store" },
  );
}

// The CSV of every cohort member's state in every wave, through the /api
// rewrite, for the URL's cohort scope.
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
