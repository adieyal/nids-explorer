import type { Metadata } from "next";
import { notFound } from "next/navigation";
import {
  CohortActions,
  CohortDetailView,
  CohortProblem,
  cohortDescription,
  cohortHref,
  cohortProblem,
  cohortVersions,
  fetchMembers,
  getCohort,
  MembersTable,
} from "@/features/cohorts";
import { listConcepts } from "@/features/concepts";
import { filterConcepts } from "@/features/filters";
import { BackendError } from "@/lib/backend";
import { readScope } from "@/lib/scope";
import { ErrorState, PageHeader } from "@/ui";

type Props = {
  params: Promise<{ id: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export const metadata: Metadata = { title: "Cohort · NIDS explorer" };

// One saved cohort: its rule or origin, versions, actions and members. An
// invalid cohort still opens; its members give way to the repair panel.
export default async function CohortDetailPage({ params, searchParams }: Props) {
  const { id } = await params,
    search = await searchParams,
    page = Math.max(1, Number([search.page ?? "1"].flat()[0]) || 1);
  const [cohort, versions, concepts, members] = await Promise.all([
    getCohort(id),
    cohortVersions(id),
    listConcepts(),
    fetchMembers({ cohort: id, page, size: 50 }).then(
      (value) => ({ value, error: null }),
      (error: unknown) => ({ value: null, error }),
    ),
  ]).catch((error: unknown) => {
    if (error instanceof BackendError && error.status === 404) notFound();
    throw error;
  });
  // A cohort problem shows the repair panel; another API error, its message.
  const problem = cohortProblem(members.error);
  if (members.error && !(members.error instanceof BackendError)) throw members.error;
  return (
    <>
      <PageHeader
        breadcrumbs={[{ label: "Saved cohorts", href: "/cohorts" }, { label: cohort.name }]}
        title={cohort.name}
        description={cohortDescription(cohort)}
        actions={<CohortActions cohort={cohort} />}
      />
      <CohortDetailView
        cohort={cohort}
        versions={versions}
        concepts={filterConcepts(concepts)}
        scope={readScope(search)}
        members={
          problem ? (
            <CohortProblem problem={problem} />
          ) : members.value === null ? (
            <ErrorState
              title="Could not list the members"
              message={(members.error as BackendError).message}
            />
          ) : (
            <MembersTable
              members={members.value}
              cohort={cohort.id}
              pageHref={(next) => `${cohortHref(cohort.id)}${next > 1 ? `?page=${next}` : ""}`}
            />
          )
        }
      />
    </>
  );
}
