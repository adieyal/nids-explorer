"use server";
import { revalidatePath } from "next/cache";

// Re-renders the current route and the shell after a mutation the server did
// not see (saving or activating a cohort through the /api rewrite), so the
// page and the shell's saved cohorts are fetched again.
export async function refresh() {
  revalidatePath("/", "layout");
}
