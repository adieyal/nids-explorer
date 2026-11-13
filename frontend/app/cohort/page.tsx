import { headers } from "next/headers";
import Cohort from "@/components/cohort";
import { listConcepts } from "@/features/concepts";
import { filterConcepts } from "@/features/filters";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { ErrorState } from "@/ui";

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export default async function CohortPage({ searchParams }: Props) {
  const [view, concepts] = await Promise.all([
    loadPage(
      "cohort",
      "/cohort",
      searchOf(await searchParams),
      (await headers()).get("cookie") ?? "",
    ).catch(viewError),
    listConcepts(),
  ]);
  if (!("page" in view))
    return (
      <ErrorState
        title="Could not open this view"
        {...view}
        breadcrumbs={[{ label: "Overview", href: "/" }]}
      />
    );
  return <Cohort view={view} concepts={filterConcepts(concepts)} />;
}
