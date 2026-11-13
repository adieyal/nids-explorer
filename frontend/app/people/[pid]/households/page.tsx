import type { Metadata } from "next";
import { headers } from "next/headers";
import { HouseholdStory } from "@/components/households";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { ErrorState } from "@/ui";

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
  const { pid } = await params;
  const view = await loadPage(
    "person_households",
    `/people/${encodeURIComponent(pid)}/households`,
    searchOf(await searchParams),
    (await headers()).get("cookie") ?? "",
  ).catch(viewError);
  if (!("page" in view))
    return (
      <ErrorState
        title="Could not open this view"
        {...view}
        breadcrumbs={[{ label: `Person ${pid}`, href: `/people/${pid}` }]}
      />
    );
  return <HouseholdStory view={view} />;
}
