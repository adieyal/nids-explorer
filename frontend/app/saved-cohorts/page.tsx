"use client";
import Link from "next/link";
import { ExplorerPage } from "@/components/explorer";
import { Heading, number } from "@/components/ui";
export default function SavedCohortsPage() {
  return (
    <ExplorerPage page="saved_cohorts">
      {(view) => (
        <>
          <Heading eyebrow="Reusable groups of people" title="Saved cohorts">
            Name a baseline selection once. Reuse the same people throughout
            the explorer.
          </Heading>
          {view.meta.saved_cohorts.map((saved) => (
            <article className="saved-card" key={saved.identifier}>
              <h2>{saved.name}</h2>
              <p>
                {number(saved.count)} fixed people · baseline wave{" "}
                {saved.baseline.wave} · saved {saved.created.slice(0, 10)}
              </p>
              <Link
                prefetch={false}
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
            <p className="empty">
              No saved cohorts yet. Define a selection on the overview and save
              it by name.
            </p>
          )}
        </>
      )}
    </ExplorerPage>
  );
}
