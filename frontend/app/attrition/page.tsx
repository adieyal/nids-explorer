import type { Metadata } from "next";
import Link from "next/link";
import { CohortProblem, loadScope } from "@/features/cohorts";
import { listConcepts } from "@/features/concepts";
import {
  FilterSummary,
  filterConcepts,
  filterLabel,
  selectionQuery,
} from "@/features/filters";
import { FilterSyntaxError, parseFilter } from "@/features/language";
import {
  AttritionSummary,
  BaselineConcepts,
  WhoDropsOut,
  attritionHref,
  loadAttrition,
  readAttritionParams,
} from "@/features/attrition";
import { PendingLinks } from "@/features/trajectories";
import { RailSummary, ShellSidebar } from "@/features/shell";
import { href } from "@/lib/api";
import { searchOf, viewError } from "@/lib/page";
import { readScope, scopeQuery } from "@/lib/scope";
import {
  Chip,
  EmptyState,
  ErrorState,
  PageHeader,
  Panel,
  SegmentedControl,
  type Wave,
} from "@/ui";
import styles from "./attrition.module.css";

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export const metadata: Metadata = { title: "Who drops out · NIDS explorer" };

function titleOf(titles: ReadonlyMap<string, string>, concept: string): string {
  const title = titles.get(concept);
  if (title === undefined) throw new Error(`The catalogue has no concept ${concept}.`);
  return title;
}

// Attrition: the baseline cohort followed to a later wave, by class, and how
// those who left differed at baseline. Everything is fetched and rendered on
// the server; every control is a URL change.
export default async function AttritionPage({ searchParams }: Props) {
  const search = searchOf(await searchParams),
    params = readAttritionParams(search),
    active = await loadScope(readScope(search));
  if (active.problem)
    return (
      <>
        <PageHeader
          breadcrumbs={[
            { label: "Overview", href: href("/", scopeQuery(search)) },
            { label: "Attrition" },
          ]}
          title="Who drops out"
        />
        <CohortProblem problem={active.problem} path="/attrition" search={search} />
      </>
    );
  const [loaded, concepts] = await Promise.all([
    loadAttrition(search, params).catch(viewError),
    listConcepts(),
  ]);
  // Without the payload there is no baseline or wave to show or link from.
  if ("message" in loaded)
    return (
      <>
        <PageHeader
          breadcrumbs={[
            { label: "Overview", href: href("/", scopeQuery(search)) },
            { label: "Attrition" },
          ]}
          title="Who drops out"
        />
        <Panel title="Who is still followed">
          <ErrorState title="Could not follow these people" {...loaded} />
          {params.weights !== null ? (
            <div className={styles.toolbar}>
              {params.weights !== "cs" ? (
                <Link href={attritionHref(search, { weights: "cs" })}>
                  Use cross-sectional weights
                </Link>
              ) : null}
              <Link href={attritionHref(search, { weights: null })}>Show unweighted</Link>
            </div>
          ) : null}
        </Panel>
      </>
    );
  const data = loaded,
    baseline = data.baseline_wave as Wave,
    at = data.at,
    selection = selectionQuery(baseline, search),
    titles = new Map(concepts.map((concept) => [concept.key, concept.title])),
    filterTexts = data.filters,
    chips = filterTexts.map((text) => {
      try {
        const filter = parseFilter(text);
        return filterLabel(filter, concepts.find((concept) => concept.key === filter.concept));
      } catch (error) {
        if (error instanceof FilterSyntaxError) return text;
        throw error;
      }
    });

  return (
    <PendingLinks>
      <ShellSidebar>
        <RailSummary wave={baseline} people={data.size_n ?? data.size} />
        <FilterSummary concepts={filterConcepts(concepts)} texts={filterTexts} />
        <Link href={`/?${selection}`}>Edit filters on the overview</Link>
      </ShellSidebar>
      <PageHeader
        breadcrumbs={[
          { label: "Overview", href: `/?${selection}` },
          { label: "Attrition" },
        ]}
        title="Who drops out"
        description={`People followed from wave ${baseline}: who is still interviewed in wave ${at}, and how those who left differed at baseline`}
        toolbar={
          <div className={styles.toolbar}>
            {baseline < 4 ? (
              <span className={styles.group}>
                <span className={styles.label}>Followed to</span>
                <SegmentedControl
                  name="at"
                  label="Followed to wave"
                  value={at}
                  options={([2, 3, 4] as const)
                    .filter((wave) => wave > baseline)
                    .map((wave) => ({
                      value: wave,
                      label: `W${wave}`,
                      href: attritionHref(search, { at: wave }),
                    }))}
                />
              </span>
            ) : null}
            <span className={styles.group}>
              <span className={styles.label}>Weights</span>
              <SegmentedControl
                name="weights"
                label="Survey weights"
                value={data.weighting === null ? "unweighted" : "cs"}
                options={[
                  {
                    value: "unweighted",
                    label: "Unweighted",
                    href: attritionHref(search, { weights: null }),
                  },
                  {
                    value: "cs",
                    label: "Weighted",
                    href: attritionHref(search, { weights: "cs" }),
                  },
                ]}
              />
            </span>
            <BaselineConcepts
              chosen={data.comparisons.map(({ concept }) => ({
                key: concept,
                title: titleOf(titles, concept),
              }))}
              concepts={filterConcepts(concepts)}
            />
          </div>
        }
      />
      {chips.length ? (
        <ul className={styles.chips} aria-label="Baseline filters">
          {chips.map((chip) => (
            <li key={chip}>
              <Chip label={chip} />
            </li>
          ))}
        </ul>
      ) : null}
      {(data.size_n ?? data.size) === 0 ? (
        <Panel title="Who is still followed">
          <EmptyState
            title="No people match this baseline selection"
            body="Broaden the filters on the overview, or choose another baseline wave."
          />
        </Panel>
      ) : (
        <div className={styles.sections}>
          <AttritionSummary data={data} selection={selection} />
          <WhoDropsOut data={data} titles={titles} />
        </div>
      )}
    </PendingLinks>
  );
}
