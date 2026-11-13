import { Overview } from "@/components/overview";
import { loadCharts } from "@/features/charts";
import { CohortProblem, loadScope } from "@/features/cohorts";
import { listConcepts } from "@/features/concepts";
import { filterConcepts } from "@/features/filters";
import { BackendError } from "@/lib/backend";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { readScope } from "@/lib/scope";
import { PageHeader } from "@/ui";

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

// The view and its charts are fetched in parallel; the charts stream in.
export default async function OverviewPage({ searchParams }: Props) {
  const search = searchOf(await searchParams);
  // A cohort that does not exist or no longer validates is shown as such,
  // never replaced by the entire dataset (ADR 0009). The overview compares.
  const scope = await loadScope(readScope(search), { compare: true });
  if (scope.problem)
    return (
      <>
        <PageHeader title="Overview" />
        <CohortProblem problem={scope.problem} path="/" search={search} />
      </>
    );
  const charts = loadCharts(search);
  // Rendered only with a view; when the view fails, nothing awaits the charts.
  charts.catch(() => undefined);
  const [result, concepts] = await Promise.all([
    loadPage("overview", "/", search).then(
      (view) => ({ view, problem: null }),
      (error: unknown) => ({
        view: null,
        problem: {
          ...viewError(error),
          filterIssues: (error as BackendError).issues,
        },
      }),
    ),
    listConcepts(),
  ]);
  return (
    <Overview
      {...result}
      concepts={filterConcepts(concepts)}
      search={search}
      charts={charts}
    />
  );
}
