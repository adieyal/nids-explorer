import type { Metadata } from "next";
import { headers } from "next/headers";
import { notFound } from "next/navigation";
import { Household } from "@/components/households";
import { listConcepts } from "@/features/concepts";
import {
  Filmstrip,
  HouseholdCards,
  householdDomains,
  loadFilmstrip,
  loadHouseholdCards,
} from "@/features/households";
import { BackendError } from "@/lib/backend";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { readCatalogue } from "@/lib/protocol";
import { ErrorState, PageHeader, formatNumber, type Wave } from "@/ui";
import { WaveRuler } from "@/ui/charts";

type Props = {
  params: Promise<{ wave: string; hhid: string }>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { wave, hhid } = await params;
  return { title: `Household ${hhid} · wave ${wave} · NIDS explorer` };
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
    cookie = (await headers()).get("cookie") ?? "",
    residents = search.get("residents") === "0" ? "0" : "1",
    domain = search.get("domain");
  const [catalog, concepts] = await Promise.all([readCatalogue(), listConcepts()]);
  const householdConcepts = new Set(
    concepts.filter((c) => c.entity === "household").map((c) => c.key),
  );
  const [view, frames, cards, domains] = await Promise.all([
    loadPage("household", `/households/${wave}/${hhid}`, search, cookie).catch(viewError),
    loadFilmstrip(wave, hhid, residents, catalog, cookie),
    loadHouseholdCards(wave, hhid, domain, concepts, catalog, cookie),
    householdDomains(householdConcepts, catalog.household_modules),
  ]).catch((error: unknown) => {
    if (error instanceof BackendError && error.status === 404) notFound();
    throw error;
  });
  const header = (
    <PageHeader
      breadcrumbs={[
        { label: "Overview", href: `/?wave=${wave}` },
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
            return frame?.hhid && w !== wave ? `/households/${w}/${frame.hhid}` : undefined;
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
        filmstrip={<Filmstrip frames={frames} wave={wave} />}
        cards={<HouseholdCards cards={cards} domains={domains} domainHref={domainHref} />}
      />
    </>
  );
}
