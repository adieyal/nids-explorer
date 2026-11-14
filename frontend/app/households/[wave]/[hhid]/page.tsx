import type { Metadata } from "next";
import { Suspense } from "react";
import { notFound } from "next/navigation";
import { Household } from "@/components/households";
import { CohortProblem, loadScope } from "@/features/cohorts";
import { listConcepts } from "@/features/concepts";
import {
  Filmstrip,
  HouseholdCards,
  HouseholdNetwork,
  householdDomains,
  loadFilmstrip,
  loadHouseholdCards,
  loadNetwork,
  type Network,
} from "@/features/households";
import { BackendError } from "@/lib/backend";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { readCatalogue } from "@/lib/protocol";
import { href } from "@/lib/api";
import { readScope, scopeQuery, withScope } from "@/lib/scope";
import { ErrorState, PageHeader, Panel, Skeleton, formatNumber, type Wave } from "@/ui";
import { WaveRuler } from "@/ui/charts";

type Props = {
  params: Promise<{ wave: string; hhid: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { wave, hhid } = await params;
  return { title: `Household ${hhid} · wave ${wave} · NIDS explorer` };
}

// The household's linked households across the waves; it streams in on its
// own, so the rest of the page does not wait for it.
async function NetworkPanel({
  loading,
  scope,
}: {
  loading: Promise<Network | ReturnType<typeof viewError>>;
  scope: URLSearchParams;
}) {
  const network = await loading;
  if ("message" in network)
    return (
      <Panel title="Household over time">
        <ErrorState title="Could not load linked households" {...network} />
      </Panel>
    );
  return <HouseholdNetwork network={network} scope={scope} />;
}

// One wave's household: its main line across the four waves (the filmstrip),
// its household measures for a domain, then the roster. Everything loads in
// parallel on the server; an unknown household is a 404.
export default async function HouseholdPage({ params, searchParams }: Props) {
  const route = await params,
    wave = Number(route.wave),
    hhid = Number(route.hhid);
  if (![1, 2, 3, 4].includes(wave) || !Number.isInteger(hhid) || hhid <= 0) notFound();
  const search = searchOf(await searchParams),
    residents = search.get("residents") === "0" ? "0" : "1",
    domain = search.get("domain"),
    cohort = readScope(search).cohort;
  // The cards compare with the cohort in scope; a missing or invalid one is
  // shown as such, before any request would fail on it.
  const scope = await loadScope({ cohort, vs: null });
  if (scope.problem)
    return (
      <>
        <PageHeader title={`Household ${hhid}`} description={`Wave ${wave}`} />
        <CohortProblem problem={scope.problem} path={`/households/${wave}/${hhid}`} search={search} />
      </>
    );
  // Started with the page's own fetches; rendered only with a view, so a
  // failure is otherwise not awaited.
  const network = loadNetwork(wave, hhid).catch(viewError);
  network.catch(() => undefined);
  const [catalog, concepts] = await Promise.all([readCatalogue(), listConcepts()]);
  const householdConcepts = new Set(
    concepts.filter((c) => c.entity === "household").map((c) => c.key),
  );
  const [view, frames, cards, domains] = await Promise.all([
    loadPage("household", `/households/${wave}/${hhid}`, search).catch(viewError),
    loadFilmstrip(wave, hhid, residents, catalog),
    loadHouseholdCards(wave, hhid, domain, concepts, catalog, cohort),
    householdDomains(householdConcepts, catalog.household_modules),
  ]).catch((error: unknown) => {
    if (error instanceof BackendError && error.status === 404) notFound();
    throw error;
  });
  const header = (
    <PageHeader
      breadcrumbs={[
        {
          label: "Overview",
          href: href("/", withScope(new URLSearchParams({ wave: String(wave) }), readScope(search))),
        },
        { label: `Household ${hhid} · wave ${wave}` },
      ]}
      title={`Household ${hhid}`}
      description={
        "page" in view
          ? `Wave ${wave} · ${formatNumber(view.data.resident_count)} residents`
          : `Wave ${wave}`
      }
      toolbar={
        <WaveRuler
          size="md"
          present={Object.fromEntries(frames.map((f) => [f.wave, f.hhid !== null])) as Record<Wave, boolean>}
          hrefFor={(w) => {
            const frame = frames.find((f) => f.wave === w);
            return frame?.hhid && w !== wave
              ? href(`/households/${w}/${frame.hhid}`, scopeQuery(search))
              : undefined;
          }}
        />
      }
    />
  );
  if (!("page" in view))
    return (
      <>
        {header}
        <ErrorState title="Could not open this household" {...view} />
      </>
    );
  const domainHref = (id: string) => {
    const next = new URLSearchParams(search);
    next.set("domain", id);
    return `/households/${wave}/${hhid}?${next}`;
  };
  return (
    <>
      {header}
      <Household
        view={view}
        filmstrip={
          <>
            <Suspense
              fallback={
                <Panel title="Household over time">
                  <Skeleton shape="chart" />
                </Panel>
              }
            >
              <NetworkPanel loading={network} scope={scopeQuery(search)} />
            </Suspense>
            <Filmstrip frames={frames} wave={wave} scope={scopeQuery(search)} />
          </>
        }
        cards={<HouseholdCards cards={cards} domains={domains} domainHref={domainHref} />}
      />
    </>
  );
}
