"use server";
import { revalidatePath } from "next/cache";
import { redirect } from "next/navigation";
import { z } from "zod";
import { href } from "@/lib/api";
import { BackendError, backendSend } from "@/lib/backend";
import { applyView, viewSchema, type ViewActionState } from "./api";

// Saved-view mutations (docs/design/phase4.md §7.5, §8.2). Failures, such as
// a name already taken, come back to the form.

const id = z.string().regex(/^[\w-]{1,64}$/);
const text = (form: FormData, name: string) => String(form.get(name) ?? "");
// The view keys a form sends as JSON: [[key, value], ...].
const paramsOf = (form: FormData) =>
  z.array(z.tuple([z.string(), z.string()])).parse(JSON.parse(text(form, "params")));
const path = (view: string) => `/views/${encodeURIComponent(view)}`;

function failure(error: unknown): ViewActionState {
  if (!(error instanceof BackendError)) throw error;
  return { status: "failed", message: error.message, issues: error.issues };
}

// Saves the overview's view keys under a name, then shows the overview (its
// URL `search`) with the new view applied.
export async function createView(_: ViewActionState, form: FormData): Promise<ViewActionState> {
  let created: z.infer<typeof viewSchema>;
  try {
    created = await backendSend(
      "/views",
      "POST",
      { name: text(form, "name"), page: "overview", params: paramsOf(form) },
      viewSchema,
    );
  } catch (error) {
    return failure(error);
  }
  revalidatePath("/", "layout");
  redirect(href("/", applyView(created, new URLSearchParams(text(form, "search")))));
}

// Renames a view, or replaces its keys with the URL's (`params`).
export async function updateView(_: ViewActionState, form: FormData): Promise<ViewActionState> {
  const body = form.has("params") ? { params: paramsOf(form) } : { name: text(form, "name") };
  try {
    await backendSend(path(id.parse(form.get("id"))), "PATCH", body, viewSchema);
  } catch (error) {
    return failure(error);
  }
  revalidatePath("/", "layout");
  return { status: "done" };
}

export async function deleteView(_: ViewActionState, form: FormData): Promise<ViewActionState> {
  try {
    await backendSend(path(id.parse(form.get("id"))), "DELETE", undefined, z.undefined());
  } catch (error) {
    return failure(error);
  }
  revalidatePath("/", "layout");
  return { status: "done" };
}
