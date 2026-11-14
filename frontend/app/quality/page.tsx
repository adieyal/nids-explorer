import type { Metadata } from "next";
import { Suspense } from "react";
import { CohortProblem, loadScope } from "@/features/cohorts";
import {
  FlagList,
  FlagPeople,
  loadFlagDefinitions,
  loadFlagPeople,
  loadQuality,
  type FlagDefinition,
  type FlagPeopleData,
  type Quality,
} from "@/features/quality";
import { href } from "@/lib/api";
import { searchOf, viewError } from "@/lib/page";
import { readScope, scopeQuery } from "@/lib/scope";
import { ErrorState, PageHeader, Panel, Skeleton } from "@/ui";
import styles from "./quality.module.css";

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export const metadata: Metadata = { title: "Data checks · NIDS explorer" };

type Problem = ReturnType<typeof viewError>;

// Each flag's count; it streams in on its own, like the people below it.
async function Checks({
  loading,
  definitions,
  selection,
}: {
  loading: Promise<Quality | Problem>;
  definitions: FlagDefinition[];
  selection: URLSearchParams;
}) {
  const quality = await loading;
  if ("message" in quality)
    return (
      <Panel title="Data checks">
        <ErrorState title="Could not load the data checks" {...quality} />
      </Panel>
    );
  return <FlagList definitions={definitions} quality={quality} selection={selection} />;
}

// The people the chosen flag raised, one page.
async function People({
  loading,
  definition,
  selection,
}: {
  loading: Promise<FlagPeopleData | Problem>;
  definition: FlagDefinition;
  selection: URLSearchParams;
}) {
  const data = await loading;
  if ("message" in data)
    return (
      <Panel title={`${definition.title}: people`}>
        <ErrorState title="Could not load these people" {...data} />
      </Panel>
    );
  return <FlagPeople definition={definition} data={data} selection={selection} />;
}

// Data checks: how many people each flag raised in the selection (the cohort,
// or everyone, at the wave and filters in the URL), and with `flag=` the
// people it raised. Every control is a URL change.
export default async function QualityPage({ searchParams }: Props) {
  const search = searchOf(await searchParams),
    active = await loadScope(readScope(search)),
    header = (
      <PageHeader
        breadcrumbs={[
          { label: "Overview", href: href("/", scopeQuery(search)) },
          { label: "Data checks" },
        ]}
        title="Data checks"
        description="People whose answers disagree between waves. Nothing is hidden or changed."
      />
    );
  if (active.problem)
    return (
      <>
        {header}
        <CohortProblem problem={active.problem} path="/quality" search={search} />
      </>
    );
  // The links carry the selection, not the page or the chosen flag.
  const selection = new URLSearchParams(search);
  selection.delete("flag");
  selection.delete("page");
  const definitions = await loadFlagDefinitions(),
    key = search.get("flag"),
    chosen = key === null ? null : definitions.find((item) => item.key === key),
    pageText = search.get("page"),
    // The API says what is wrong with a page it cannot read.
    page = pageText !== null && /^\d+$/.test(pageText) ? Number(pageText) : 1;
  // Started together; rendered inside their own Suspense, so a failure is
  // otherwise not awaited.
  const quality = loadQuality(search).catch(viewError);
  quality.catch(() => undefined);
  const people = chosen ? loadFlagPeople(search, chosen.key, page).catch(viewError) : null;
  people?.catch(() => undefined);
  return (
    <>
      {header}
      <div className={styles.sections}>
        <Suspense
          fallback={
            <Panel title="Data checks">
              <Skeleton shape="table" />
            </Panel>
          }
        >
          <Checks loading={quality} definitions={definitions} selection={selection} />
        </Suspense>
        {chosen && people ? (
          <Suspense
            fallback={
              <Panel title={`${chosen.title}: people`}>
                <Skeleton shape="table" />
              </Panel>
            }
          >
            <People loading={people} definition={chosen} selection={selection} />
          </Suspense>
        ) : key !== null ? (
          <Panel title="Flagged people">
            <ErrorState
              title="No such data check"
              message={`No data check is called ${key}.`}
            />
          </Panel>
        ) : null}
      </div>
    </>
  );
}
