import type { Metadata } from "next";
import { notFound, redirect } from "next/navigation";
import {
  CohortEditor,
  cohortHref,
  editorWave,
  getCohort,
  ruleCount,
} from "@/features/cohorts";
import { listConcepts } from "@/features/concepts";
import { filterConcepts } from "@/features/filters";
import { BackendError } from "@/lib/backend";
import { searchOf } from "@/lib/page";
import { PageHeader, WaveSwitcher, type Wave } from "@/ui";

type Props = {
  params: Promise<{ id: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export const metadata: Metadata = { title: "Edit cohort · NIDS explorer" };

// Edits a saved cohort. Like the new-cohort editor its URL is its state; it
// opens at the cohort's current wave and filters. An invalid cohort's issues
// are listed, and the chips mark the filters they concern.
export default async function EditCohortPage({ params, searchParams }: Props) {
  const { id } = await params,
    search = searchOf(await searchParams),
    cohort = await getCohort(id).catch((error: unknown) => {
      if (error instanceof BackendError && error.status === 404) notFound();
      throw error;
    }),
    edit = `${cohortHref(cohort.id)}/edit`;
  if (!search.has("wave")) {
    const start = new URLSearchParams({ wave: String(cohort.wave) });
    for (const text of cohort.filters ?? []) start.append("f", text);
    redirect(`${edit}?${start}`);
  }
  const wave = editorWave(search),
    filters = search.getAll("f"),
    dynamic = cohort.kind === "dynamic";
  const [{ count, issues }, concepts] = await Promise.all([
    dynamic ? ruleCount(wave, filters) : { count: null, issues: [] },
    listConcepts(),
  ]);
  const waveHref = (w: Wave) => {
    const next = new URLSearchParams(search);
    next.set("wave", String(w));
    return `${edit}?${next}`;
  };
  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: "Saved cohorts", href: "/cohorts" },
          { label: cohort.name, href: cohortHref(cohort.id) },
          { label: cohort.status === "invalid" ? "Repair" : "Edit" },
        ]}
        title={cohort.status === "invalid" ? `Repair “${cohort.name}”` : `Edit “${cohort.name}”`}
        description={
          dynamic
            ? `Version ${cohort.version}. Change the wave or the filters, then save.`
            : `Snapshot, version ${cohort.version}. Rename it or change its baseline wave.`
        }
        toolbar={<WaveSwitcher wave={wave} hrefFor={waveHref} />}
      />
      <CohortEditor
        cohort={cohort}
        wave={wave}
        filters={dynamic ? filters : []}
        count={count}
        countIssues={issues}
        concepts={filterConcepts(concepts)}
      />
    </>
  );
}
