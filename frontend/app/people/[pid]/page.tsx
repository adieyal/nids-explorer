import type { Metadata } from "next";
import { headers } from "next/headers";
import { PersonProfile } from "@/components/person";
import { listConcepts } from "@/features/concepts";
import { filterConcepts } from "@/features/filters";
import { loadTimeline } from "@/features/people";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { ErrorState } from "@/ui";

type Props = {
  params: Promise<{ pid: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `Person ${(await params).pid} · NIDS explorer` };
}

// The person page and its timeline are fetched in parallel; either one's 404
// renders the not-found page.
export default async function PersonPage({ params, searchParams }: Props) {
  const { pid } = await params,
    search = searchOf(await searchParams),
    cookie = (await headers()).get("cookie") ?? "";
  const [view, timeline, concepts] = await Promise.all([
    loadPage("person", `/people/${encodeURIComponent(pid)}`, search, cookie).catch(
      viewError,
    ),
    loadTimeline(pid, search, cookie).catch(viewError),
    listConcepts(),
  ]);
  const failed = (error: ReturnType<typeof viewError>) => (
    <ErrorState
      title="Could not open this view"
      {...error}
      breadcrumbs={[{ label: "Overview", href: "/" }]}
    />
  );
  if (!("page" in view)) return failed(view);
  if ("message" in timeline) return failed(timeline);
  return (
    <PersonProfile
      view={view}
      timeline={timeline}
      catalogue={concepts}
      concepts={filterConcepts(concepts)}
      params={search}
    />
  );
}
