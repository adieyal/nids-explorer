import { headers } from "next/headers";
import Link from "next/link";
import { Heading } from "@/components/ui";
import { loadPage, searchOf, viewError } from "@/lib/page";
import { EmptyState, ErrorState } from "@/ui";
import { number } from "@/ui/format";

type Props = {
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export default async function SavedCohortsPage({ searchParams }: Props) {
  const view = await loadPage(
    "saved_cohorts",
    "/saved-cohorts",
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
  return (
    <>
      <Heading eyebrow="Reusable groups of people" title="Saved cohorts">
        Name a baseline selection once. Reuse the same people throughout the
        explorer.
      </Heading>
      {view.meta.saved_cohorts.map((saved) => (
        <article className="saved-card" key={saved.identifier}>
          <h2>{saved.name}</h2>
          <p>
            {number(saved.count)} fixed people · baseline wave{" "}
            {saved.baseline.wave} · saved {saved.created.slice(0, 10)}
          </p>
          <Link
            className="button secondary"
            href={`/cohort?cohort_id=${saved.identifier}`}
          >
            Open this cohort
          </Link>
          <details>
            <summary>Baseline definition</summary>
            <dl className="codes">
              {Object.entries(saved.baseline)
                .filter(([, value]) => value !== null)
                .map(([key, value]) => (
                  <div key={key}>
                    <dt>{key}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
            </dl>
          </details>
        </article>
      ))}
      {!view.meta.saved_cohorts.length && (
        <EmptyState
          title="No saved cohorts yet."
          body="Define a selection on the overview and save it by name."
        />
      )}
    </>
  );
}
