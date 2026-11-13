import { headers } from "next/headers";
import Variables from "@/components/variables";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { ErrorState } from "@/ui";

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export default async function VariablesPage({ searchParams }: Props) {
  const view = await loadPage(
    "variables",
    "/variables",
    searchOf(await searchParams),
    (await headers()).get("cookie") ?? "",
  ).catch(viewError);
  if (!("page" in view))
    return (
      <ErrorState
        title="Could not open this view"
        {...view}
        breadcrumbs={[{ label: "Overview", href: "/" }]}
      />
    );
  return <Variables view={view} />;
}
