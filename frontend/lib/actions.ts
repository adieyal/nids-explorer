"use server";
import { revalidatePath } from "next/cache";
import { z } from "zod";
import { textSuggestions } from "./protocol";

// Re-renders the current route and the shell after a mutation the server did
// not see (saving or activating a cohort through the /api rewrite), so the
// page and the shell's saved cohorts are fetched again.
export async function refresh() {
  revalidatePath("/", "layout");
}

const scopeSchema = z.enum(["variables", "fields"]);

// Variable or field suggestions for the search inputs, named on the server so
// the catalogue stays there. `query` holds the suggestion endpoint's
// parameters.
export async function suggest(
  query: string,
  scope: "variables" | "fields",
): Promise<{ value: string; label: string }[]> {
  return textSuggestions(
    new URLSearchParams(z.string().parse(query)),
    scopeSchema.parse(scope),
  );
}
