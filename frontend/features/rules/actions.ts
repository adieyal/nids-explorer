"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { z } from "zod";
import type { Issue } from "@/lib/api";
import { BackendError, backendSend } from "@/lib/backend";
import { savedConceptSchema } from "./api";

// Saving a checked rule (docs/design/phase5.md §9.2, §8.3), as
// features/cohorts/actions.ts does for the cohort editor. Failures come back
// to the form; success re-renders the shell and opens what was saved.

export type SaveState =
  | { status: "idle" }
  | { status: "failed"; message: string; issues: Issue[] };

const text = (form: FormData, name: string) => String(form.get(name) ?? "").trim();
const created = z.object({ id: z.string() });

async function save(send: () => Promise<string>): Promise<SaveState> {
  let target: string;
  try {
    target = await send();
  } catch (error) {
    if (!(error instanceof BackendError)) throw error;
    return { status: "failed", message: error.message, issues: error.issues };
  }
  revalidatePath("/", "layout");
  redirect(target);
}

// "Save as cohort": phase 4's `POST /cohorts` with the check's compact
// `filters`, then the cohort's page.
export async function saveCohort(_: SaveState, form: FormData): Promise<SaveState> {
  const body = {
    name: text(form, "name"),
    kind: z.enum(["dynamic", "snapshot"]).parse(form.get("kind")),
    wave: z.coerce.number().int().min(1).max(4).parse(form.get("wave")),
    filters: form.getAll("f").map(String),
  };
  return save(async () => {
    const cohort = await backendSend("/cohorts", "POST", body, created);
    return `/cohorts/${encodeURIComponent(cohort.id)}`;
  });
}

// "Save as concept": the rule's readable text as a user concept's
// definition, where a predicate is a flag. The key is written after `my.`;
// an empty unit is sent as null, which the API reads as the inferred unit.
export async function saveConcept(_: SaveState, form: FormData): Promise<SaveState> {
  const unit = text(form, "unit");
  const body = {
    key: `my.${text(form, "key")}`,
    title: text(form, "title"),
    definition: text(form, "definition"),
    unit: unit === "" ? null : unit,
    note: text(form, "note"),
  };
  return save(async () => {
    const concept = await backendSend("/concepts", "POST", body, savedConceptSchema);
    return `/concepts/${encodeURIComponent(concept.key)}`;
  });
}
