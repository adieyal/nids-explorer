import type { Metadata } from "next";
import {
  CohortList,
  CombineForm,
  getCohort,
  listCohorts,
} from "@/features/cohorts";
import { href } from "@/lib/api";
import { BackendError } from "@/lib/backend";
import { searchOf } from "@/lib/page";
import { scopeQuery } from "@/lib/scope";
import { Button, EmptyState, PageHeader, Panel } from "@/ui";

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export const metadata: Metadata = { title: "Saved cohorts · NIDS explorer" };

// The saved cohorts, with each dynamic cohort's count evaluated in parallel,
// and the form that combines two of them.
export default async function CohortsPage({ searchParams }: Props) {
  const cohorts = await listCohorts(),
    search = searchOf(await searchParams);
  const counts = Object.fromEntries(
    await Promise.all(
      cohorts
        .filter((cohort) => cohort.kind === "dynamic" && cohort.status === "ok")
        .map(async (cohort) => {
          try {
            return [cohort.id, (await getCohort(cohort.id)).count] as const;
          } catch (error) {
            // Deleted since the list was read: no count.
            if (error instanceof BackendError) return [cohort.id, null] as const;
            throw error;
          }
        }),
    ),
  );
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Overview", href: href("/", scopeQuery(search)) }, { label: "Saved cohorts" }]}
        title="Saved cohorts"
        description="Named groups of people to open, follow over time and compare."
        actions={
          <Button variant="primary" href="/cohorts/new?wave=4">
            New cohort
          </Button>
        }
      />
      {cohorts.length ? (
        <Panel padding="md">
          <CohortList cohorts={cohorts} counts={counts} />
        </Panel>
      ) : (
        <EmptyState
          title="No saved cohorts yet"
          body="Choose filters on the overview, then use Save cohort, or start a new cohort here. A dynamic cohort keeps its rule; a snapshot keeps today’s people."
          action={<Button href="/cohorts/new?wave=4">New cohort</Button>}
        />
      )}
      {cohorts.length >= 2 && (
        <Panel title="Combine two cohorts">
          <CombineForm cohorts={cohorts} />
        </Panel>
      )}
    </>
  );
}
