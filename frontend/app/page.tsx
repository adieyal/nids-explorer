import { headers } from "next/headers";
import { Overview } from "@/components/overview";
import { loadCharts } from "@/features/charts";
import { listConcepts } from "@/features/concepts";
import { filterConcepts } from "@/features/filters";
import { BackendError } from "@/lib/backend";
import { loadPage, searchOf, viewError } from "@/lib/page";

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

// The view and its charts are fetched in parallel; the charts stream in.
export default async function OverviewPage({ searchParams }: Props) {
  const search = searchOf(await searchParams),
    cookie = (await headers()).get("cookie") ?? "",
    charts = loadCharts(search, cookie);
  // Rendered only with a view; when the view fails, nothing awaits the charts.
  charts.catch(() => undefined);
  const [result, concepts] = await Promise.all([
    loadPage("overview", "/", search, cookie).then(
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
