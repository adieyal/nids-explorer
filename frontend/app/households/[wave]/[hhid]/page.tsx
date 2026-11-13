import type { Metadata } from "next";
import { headers } from "next/headers";
import { Household } from "@/components/households";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { ErrorState } from "@/ui";

type Props = {
  params: Promise<{ wave: string; hhid: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { wave, hhid } = await params;
  return { title: `Household ${hhid} · wave ${wave} · NIDS explorer` };
}

export default async function HouseholdPage({ params, searchParams }: Props) {
  const { wave, hhid } = await params;
  const view = await loadPage(
    "household",
    `/households/${encodeURIComponent(wave)}/${encodeURIComponent(hhid)}`,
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
  return <Household view={view} />;
}
