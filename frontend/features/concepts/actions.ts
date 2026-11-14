"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { z } from "zod";
import type { Issue } from "@/lib/api";
import { BackendError, backendSend } from "@/lib/backend";

// User concept mutations (docs/design/phase5.md §8.2, §9.3), as
// features/cohorts/actions.ts does for cohorts: each reads its form, sends it
// to the API, re-renders the shell and opens the next page. Failures come back
// to the form.

export type ConceptActionState =
  | { status: "idle" }
  | { status: "failed"; message: string; issues: Issue[] };

const text = (form: FormData, name: string) => String(form.get(name) ?? "").trim();
const userKey = z.string().regex(/^my\.[a-z][a-z0-9_]*$/);
const saved = z.object({ key: z.string() });
const none = z.undefined();
const path = (key: string) => `/concepts/${encodeURIComponent(key)}`;

// What the form sends of a concept; an empty unit is null, which the API reads
// as the inferred unit.
function fields(form: FormData) {
  const unit = text(form, "unit");
  return {
    title: text(form, "title"),
    definition: text(form, "definition"),
    unit: unit === "" ? null : unit,
    note: text(form, "note"),
  };
}

// Runs `send`; on success re-renders and goes to `target`.
async function mutate(send: () => Promise<unknown>, target: string): Promise<ConceptActionState> {
  try {
    await send();
  } catch (error) {
    if (!(error instanceof BackendError)) throw error;
    // A refused delete (409 concept_in_use) says which concepts read this one.
    const message =
      error.code === "concept_in_use"
        ? `${error.message} Change or delete those concepts first.`
        : error.message;
    return { status: "failed", message, issues: error.issues };
  }
  revalidatePath("/", "layout");
  redirect(target);
}

// A new concept: its key is written after `my.`.
export async function createConcept(
  _: ConceptActionState,
  form: FormData,
): Promise<ConceptActionState> {
  const key = userKey.parse(`my.${text(form, "key")}`);
  return mutate(() => backendSend("/concepts", "POST", { key, ...fields(form) }, saved), path(key));
}

// Saves a changed title, definition, unit and note; the key cannot change.
export async function updateConcept(
  _: ConceptActionState,
  form: FormData,
): Promise<ConceptActionState> {
  const key = userKey.parse(form.get("key"));
  return mutate(() => backendSend(path(key), "PATCH", fields(form), saved), path(key));
}

// Deletes a concept the API does not find in use by another.
export async function deleteConcept(
  _: ConceptActionState,
  form: FormData,
): Promise<ConceptActionState> {
  const key = userKey.parse(form.get("key"));
  return mutate(() => backendSend(path(key), "DELETE", undefined, none), "/concepts");
}
