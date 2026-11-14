import type { Metadata } from "next";
import { Suspense } from "react";
import { PersonProfile } from "@/components/person";
import { CohortProblem, loadScope } from "@/features/cohorts";
import { listConcepts } from "@/features/concepts";
import { filterConcepts } from "@/features/filters";
import { EventStrip, loadPersonEvents, type PersonEvents } from "@/features/life-events";
import { FamilyElsewhere, loadRelatives, type Relatives } from "@/features/kinship";
import { loadTimeline } from "@/features/people";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { href } from "@/lib/api";
import { readScope, scopeQuery } from "@/lib/scope";
import { ErrorState, PageHeader, Panel, Skeleton } from "@/ui";

type Props = {
  params: Promise<{ pid: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  return { title: `Person ${(await params).pid} · NIDS explorer` };
}

// The person's mother, father and partner by wave; it streams in on its own,
// so the rest of the page does not wait for it.
async function Family({
  loading,
  scope,
}: {
  loading: Promise<Relatives | ReturnType<typeof viewError>>;
  scope: URLSearchParams;
}) {
  const relatives = await loading;
  if ("message" in relatives)
    return (
      <Panel title="Parents and partner">
        <ErrorState title="Could not load parents and partner" {...relatives} />
      </Panel>
    );
  return <FamilyElsewhere relatives={relatives} scope={scope} />;
}

// The person's life events; they stream in on their own, like the family.
async function Events({
  loading,
  scope,
}: {
  loading: Promise<PersonEvents | ReturnType<typeof viewError>>;
  scope: URLSearchParams;
}) {
  const events = await loading;
  if ("message" in events)
    return (
      <Panel title="Life events">
        <ErrorState title="Could not load life events" {...events} />
      </Panel>
    );
  return <EventStrip events={events} scope={scope} />;
}

// The person page and its timeline are fetched in parallel; either one's 404
// renders the not-found page. The cohort in scope is the population the
// cards compare with; a missing or invalid one is shown as such first.
export default async function PersonPage({ params, searchParams }: Props) {
  const { pid } = await params,
    search = searchOf(await searchParams),
    scope = await loadScope(readScope(search));
  if (scope.problem)
    return (
      <>
        <PageHeader breadcrumbs={[{ label: "Overview", href: href("/", scopeQuery(search)) }]} title={`Person ${pid}`} />
        <CohortProblem problem={scope.problem} path={`/people/${pid}`} search={search} />
      </>
    );
  // Started with the page's own fetches; rendered only with a view, so a
  // failure is otherwise not awaited.
  const relatives = loadRelatives(pid).catch(viewError);
  relatives.catch(() => undefined);
  const events = loadPersonEvents(pid).catch(viewError);
  events.catch(() => undefined);
  const [view, timeline, concepts] = await Promise.all([
    loadPage("person", `/people/${encodeURIComponent(pid)}`, search).catch(viewError),
    loadTimeline(pid, search).catch(viewError),
    listConcepts(),
  ]);
  const failed = (error: ReturnType<typeof viewError>) => (
    <ErrorState
      title="Could not open this view"
      {...error}
      breadcrumbs={[{ label: "Overview", href: href("/", scopeQuery(search)) }]}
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
      events={
        <Suspense
          fallback={
            <Panel title="Life events">
              <Skeleton shape="text" />
            </Panel>
          }
        >
          <Events loading={events} scope={scopeQuery(search)} />
        </Suspense>
      }
      family={
        <Suspense
          fallback={
            <Panel title="Parents and partner">
              <Skeleton shape="table" />
            </Panel>
          }
        >
          <Family loading={relatives} scope={scopeQuery(search)} />
        </Suspense>
      }
    />
  );
}
