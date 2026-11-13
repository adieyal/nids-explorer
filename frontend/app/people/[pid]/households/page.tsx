import type { Metadata } from "next";
import { HouseholdStory } from "@/components/households";
import { CohortProblem, loadScope } from "@/features/cohorts";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { href } from "@/lib/api";
import { readScope, scopeQuery } from "@/lib/scope";
import { ErrorState, PageHeader } from "@/ui";

type Props = {
  params: Promise<{ pid: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `Households across waves · Person ${(await params).pid}` };
}

// Every snapshot is loaded at once: wave, association and residency then
// select one in place, without a request.
export default async function PersonHouseholdsPage({
  params,
  searchParams,
}: Props) {
  const { pid } = await params,
    search = searchOf(await searchParams),
    path = `/people/${encodeURIComponent(pid)}/households`,
    scope = await loadScope(readScope(search));
  if (scope.problem)
    return (
      <>
        <PageHeader title="Households across waves" />
        <CohortProblem problem={scope.problem} path={path} search={search} />
      </>
    );
  const view = await loadPage("person_households", path, search).catch(viewError);
  if (!("page" in view))
    return (
      <ErrorState
        title="Could not open this view"
        {...view}
        breadcrumbs={[{ label: `Person ${pid}`, href: href(`/people/${pid}`, scopeQuery(search)) }]}
      />
    );
  return <HouseholdStory view={view} />;
}
