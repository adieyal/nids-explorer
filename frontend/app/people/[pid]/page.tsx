import type { Metadata } from "next";
import { headers } from "next/headers";
import { PersonProfile } from "@/components/person";
import { listConcepts } from "@/features/concepts";
import { filterConcepts } from "@/features/filters";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { ErrorState } from "@/ui";

type Props = {
  params: Promise<{ pid: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `Person ${(await params).pid} · NIDS explorer` };
}

export default async function PersonPage({ params, searchParams }: Props) {
  const { pid } = await params,
    search = searchOf(await searchParams);
  const [view, concepts] = await Promise.all([
    loadPage(
      "person",
      `/people/${encodeURIComponent(pid)}`,
      search,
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
  return (
    <PersonProfile
      view={view}
      concepts={filterConcepts(concepts)}
      params={search}
    />
  );
}
