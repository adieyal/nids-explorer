import type { Metadata } from "next";
import { CohortEditor, editorWave, ruleCount } from "@/features/cohorts";
import { listConcepts } from "@/features/concepts";
import { filterConcepts } from "@/features/filters";
import { searchOf } from "@/lib/page";
import { PageHeader, WaveSwitcher, type Wave } from "@/ui";

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export const metadata: Metadata = { title: "New cohort · NIDS explorer" };

// A new cohort. Its URL is its state: `wave` and the `f=` filters.
export default async function NewCohortPage({ searchParams }: Props) {
  const search = searchOf(await searchParams),
    wave = editorWave(search),
    filters = search.getAll("f");
  const [{ count, issues }, concepts] = await Promise.all([
    ruleCount(wave, filters),
    listConcepts(),
  ]);
  const waveHref = (w: Wave) => {
    const next = new URLSearchParams(search);
    next.set("wave", String(w));
    return `/cohorts/new?${next}`;
  };
  return (
    <>
      <PageHeader
        breadcrumbs={[
          { label: "Saved cohorts", href: "/cohorts" },
          { label: "New cohort" },
        ]}
        title="New cohort"
        description="Choose the wave and the filters that define who is in it."
        toolbar={<WaveSwitcher wave={wave} hrefFor={waveHref} />}
      />
      <CohortEditor
        wave={wave}
        filters={filters}
        count={count}
        countIssues={issues}
        concepts={filterConcepts(concepts)}
      />
    </>
  );
}
