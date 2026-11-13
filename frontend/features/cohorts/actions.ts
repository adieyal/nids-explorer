"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { z } from "zod";
import { BackendError, backendSend } from "@/lib/backend";
import { cohortDetailSchema, getCohort, type ActionState } from "./api";

// Cohort mutations (docs/design/phase4.md §7.2, §8.2). Each reads its form,
// sends it to the API and re-renders the shell and the page; edits carry the
// version the form was rendered with (`expected_version`). Failures come back
// to the form as an ActionState; a stale version is reported with the
// version that is now current, and the page re-renders to show it.

const id = z.string().regex(/^[\w-]{1,64}$/);
const text = (form: FormData, name: string) => String(form.get(name) ?? "");
const whole = (form: FormData, name: string) =>
  z.coerce.number().int().positive().parse(form.get(name));
const path = (cohort: string) => `/cohorts/${encodeURIComponent(cohort)}`;
const none = z.undefined();

async function failure(error: unknown, cohort?: string): Promise<ActionState> {
  if (!(error instanceof BackendError)) throw error;
  if (error.code === "cohort_stale" && cohort) {
    const current = await getCohort(cohort).catch((reason: unknown) => {
      if (reason instanceof BackendError) return null;
      throw reason;
    });
    revalidatePath("/", "layout");
    if (!current)
      return {
        status: "failed",
        message: "This cohort was deleted elsewhere after this page opened.",
        issues: [],
        stale: true,
      };
    return {
      status: "failed",
      message: `“${current.name}” was changed elsewhere after this page opened; it is now at version ${current.version}. The page now shows that version. Check it, then save again.`,
      issues: [],
      stale: true,
    };
  }
  return { status: "failed", message: error.message, issues: error.issues, stale: false };
}

// Runs `send`; on success re-renders and goes to `target(result)` if given.
async function mutate<T>(
  send: () => Promise<T>,
  cohort: string | undefined,
  target?: (result: T) => string,
): Promise<ActionState> {
  let result: T;
  try {
    result = await send();
  } catch (error) {
    return failure(error, cohort);
  }
  revalidatePath("/", "layout");
  if (target) redirect(target(result));
  return { status: "done" };
}

// A new cohort from the editor: its name, kind, wave and f= filters.
export async function createCohort(_: ActionState, form: FormData): Promise<ActionState> {
  const body = {
    name: text(form, "name"),
    kind: z.enum(["dynamic", "snapshot"]).parse(form.get("kind")),
    wave: whole(form, "wave"),
    filters: form.getAll("f").map(String),
  };
  return mutate(
    () => backendSend("/cohorts", "POST", body, cohortDetailSchema),
    undefined,
    (created) => path(created.id),
  );
}

// The editor's save: name and wave, and the filters of a dynamic cohort. A
// definition that differs from the current one appends a version.
export async function updateCohort(_: ActionState, form: FormData): Promise<ActionState> {
  const cohort = id.parse(form.get("id")),
    dynamic = form.get("kind") === "dynamic";
  const body = {
    expected_version: whole(form, "expected_version"),
    name: text(form, "name"),
    wave: whole(form, "wave"),
    ...(dynamic ? { filters: form.getAll("f").map(String) } : {}),
  };
  return mutate(
    () => backendSend(path(cohort), "PATCH", body, cohortDetailSchema),
    cohort,
    () => path(cohort),
  );
}

// A new name; renaming appends no version.
export async function renameCohort(_: ActionState, form: FormData): Promise<ActionState> {
  const cohort = id.parse(form.get("id"));
  const body = { expected_version: whole(form, "expected_version"), name: text(form, "name") };
  return mutate(() => backendSend(path(cohort), "PATCH", body, cohortDetailSchema), cohort);
}

export async function duplicateCohort(_: ActionState, form: FormData): Promise<ActionState> {
  const cohort = id.parse(form.get("id"));
  return mutate(
    () =>
      backendSend(`${path(cohort)}/duplicate`, "POST", { name: text(form, "name") }, cohortDetailSchema),
    cohort,
    (created) => path(created.id),
  );
}

// Freezes the cohort's current members as a new snapshot.
export async function snapshotCohort(_: ActionState, form: FormData): Promise<ActionState> {
  const cohort = id.parse(form.get("id"));
  return mutate(
    () =>
      backendSend(`${path(cohort)}/snapshot`, "POST", { name: text(form, "name") }, cohortDetailSchema),
    cohort,
    (created) => path(created.id),
  );
}

// Union, intersection or difference (A \ B) of two cohorts, saved as a snapshot.
export async function combineCohorts(_: ActionState, form: FormData): Promise<ActionState> {
  const body = {
    operation: z.enum(["union", "intersection", "difference"]).parse(form.get("operation")),
    a: id.parse(form.get("a")),
    b: id.parse(form.get("b")),
    name: text(form, "name"),
  };
  return mutate(
    () => backendSend("/cohorts/combine", "POST", body, cohortDetailSchema),
    undefined,
    (created) => path(created.id),
  );
}

export async function deleteCohort(_: ActionState, form: FormData): Promise<ActionState> {
  const cohort = id.parse(form.get("id"));
  return mutate(
    () => backendSend(path(cohort), "DELETE", undefined, none),
    cohort,
    () => "/cohorts",
  );
}

// Appends a version that copies `version`.
export async function restoreVersion(_: ActionState, form: FormData): Promise<ActionState> {
  const cohort = id.parse(form.get("id"));
  const body = {
    version: whole(form, "version"),
    expected_version: whole(form, "expected_version"),
  };
  return mutate(
    () => backendSend(`${path(cohort)}/restore`, "POST", body, cohortDetailSchema),
    cohort,
  );
}
