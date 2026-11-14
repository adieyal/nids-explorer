import { redirect } from "next/navigation";
import { Overview } from "@/components/overview";
import { loadCharts } from "@/features/charts";
import { CohortProblem, loadScope } from "@/features/cohorts";
import { listConcepts } from "@/features/concepts";
import { filterConcepts, selectionQuery } from "@/features/filters";
import { loadFlagDefinitions, loadQuality } from "@/features/quality";
import { VIEW, applyView, listViews, viewParams } from "@/features/views";
import { href } from "@/lib/api";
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
  const [scope, views] = await Promise.all([
    loadScope(readScope(search), { compare: true }),
    listViews(),
  ]);
  // A view named without its keys (typed by hand) is expanded (§4.4).
  const named = views.find((view) => view.id === search.get(VIEW));
  if (named && !viewParams(search).length) redirect(href("/", applyView(named, search)));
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
  // The data-quality counts of the same selection, streamed in after the
  // view; they need its wave. A failure is shown in place of the summary.
  const checks = result.view
    ? Promise.all([
        loadQuality(selectionQuery(result.view.data.filters.wave, search)),
        loadFlagDefinitions(),
      ]).then(
        ([quality, definitions]) => ({ quality, definitions }),
        viewError,
      )
    : null;
  checks?.catch(() => undefined);
  return (
    <Overview
      {...result}
      checks={checks}
      concepts={filterConcepts(concepts)}
      search={search}
      charts={charts}
      views={views}
    />
  );
}
