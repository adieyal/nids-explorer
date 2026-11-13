import Link from "next/link";
import type { Concept } from "@/features/concepts";
import { DomainEditor } from "@/features/domains";
import { selectionQuery, type FilterConcept } from "@/features/filters";
import { PersonTimeline, type Timeline } from "@/features/people";
import { domainSchema, href, type View } from "@/lib/api";
import { readScope } from "@/lib/scope";
import { Button, PageHeader, Panel, type Crumb, type Wave } from "@/ui";
import styles from "./person.module.css";
import { number, SourceFields } from "./ui";
// The person page, rendered on the server; the domain editor and the source
// field search are its client leaves. `params` is the page URL's query,
// `timeline` the person across waves for the selected domain, `catalogue` the
// curated concepts and `concepts` those the domain editor's picker offers.
export function PersonProfile({
  view,
  timeline,
  catalogue,
  concepts,
  params,
}: {
  view: View<"person">;
  timeline: Timeline;
  catalogue: Concept[];
  concepts: FilterConcept[];
  params: URLSearchParams;
}) {
  const { data, meta } = view,
    base = selectionQuery(data.filters.wave, params),
    cohort = data.navigation_context,
    path = `/people/${data.pid}`,
    domain = data.domain_tabs.find((tab) => tab.id === data.selected_domain);
  if (!domain)
    throw new Error(`The selected domain ${data.selected_domain} is not listed.`);
  if (timeline.domain !== domain.id)
    throw new Error(
      `The timeline shows domain ${timeline.domain}, not ${domain.id}. Reload this page.`,
    );
  const builtInKey = domainSchema.safeParse(domain.id),
    basedOn = domain.based_on ? data.domains[domain.based_on] : undefined,
    description = domain.builtin
      ? builtInKey.success && data.domains[builtInKey.data].description
      : basedOn
        ? `Your domain, first copied from ${basedOn.title}.`
        : "Your domain.",
    titles = Object.fromEntries(
      domain.concepts.flatMap((key, index) => {
        const indicator = data.domain_indicators[`${domain.id}:${index}`];
        return indicator ? [[key, indicator.title]] : [];
      }),
    );
  // The way up follows how the person was reached: from a household, from
  // the cohort page, or from the overview.
  const overview: Crumb = { label: "Overview", href: href("/", base) },
    crumbs: Crumb[] = data.from_household
      ? [
          overview,
          {
            label: `Household ${data.from_household} · wave ${data.from_wave}`,
            href: href(`/households/${data.from_wave}/${data.from_household}`, base, {
              wave: data.from_wave,
              residents: data.from_residents,
            }),
          },
          { label: `Person ${data.pid}` },
        ]
      : cohort.cohort_wave
        ? [
            overview,
            {
              label: "Cohort over time",
              href: href("/cohort", selectionQuery(Number(cohort.cohort_wave), params), {
                follow_wave: cohort.cohort_follow,
                state: cohort.cohort_state,
              }),
            },
            { label: `Person ${data.pid}` },
          ]
        : [overview, { label: `Person ${data.pid}` }];
  // The timeline's own statuses: observed is a wave with an interview record,
  // not a deceased wave or one with no evidence.
  const observed = timeline.waves.filter((wave) => wave.status === "observed").length,
    person = data.current.person,
    summary = [
      person?.gender,
      person && person.age !== null ? `${number(person.age)} in wave ${data.filters.wave}` : null,
      `${observed} of ${timeline.waves.length} waves observed`,
    ]
      .filter(Boolean)
      .join(" · ");
  return (
    <>
      <PageHeader
        breadcrumbs={crumbs}
        title={`Person ${data.pid}`}
        description={summary}
        actions={
          <Button
            href={href(`${path}/households`, params, {
              module: null,
              field: null,
              hhid: null,
              residents: 0,
            })}
          >
            Households across waves
          </Button>
        }
      />
      {data.current.person ? (
        <div className="person-context">
          <span>Wave {data.filters.wave}</span>
          <span>{number(data.current.person.age)} years</span>
          <span>{data.current.person.gender}</span>
          <span>{data.current.person.outcome}</span>
        </div>
      ) : (
        <p className="empty">
          No evidence for this person in this wave. Absence is not evidence of
          death, a move or a zero value.
        </p>
      )}
      <PersonTimeline
        timeline={timeline}
        catalogue={catalogue}
        tabs={data.domain_tabs}
        wave={data.filters.wave as Wave}
        path={path}
        params={params}
        householdParams={base}
        toolbar={
          <div className="section-heading">
            <div>
              <h2>{domain.name}</h2>
              {description && <p>{description}</p>}
            </div>
            <DomainEditor
              selected={domain}
              titles={titles}
              concepts={concepts}
            />
          </div>
        }
        note={
          <p className="comparison-note">
            {readScope(params).cohort
              ? "Comparisons use the cohort in scope, named on each card, with usable values in the same wave."
              : "Comparisons use the full same-wave dataset with usable values."}{" "}
            These are unweighted. Household indicators compare households once
            each.
          </p>
        }
      />
      {data.selected_domain === "family" && (
        <section className="family-strip">
          <strong>Recorded parents</strong>
          {[
            ["Mother", data.current.mother],
            ["Father", data.current.father],
          ].map(([label, parent]) =>
            typeof parent === "string" ? null : (
              <span key={String(label)}>
                {String(label)}:{" "}
                {parent.pid && parent.indexed ? (
                  <Link
                    href={href(`/people/${parent.pid}`, params)}
                  >
                    {parent.pid}
                  </Link>
                ) : (
                  (parent.pid ?? parent.label)
                )}
              </span>
            ),
          )}
        </section>
      )}
      <Panel title="Roster-listed households">
        {data.memberships.length ? (
          <ul className={styles.households}>
            {data.memberships.map(([wave, hhid, residency, relationship]) => (
              <li key={`${wave}-${hhid}`}>
                <Link
                  className={styles.household}
                  href={href(`/households/${wave}/${hhid}`, base, { wave })}
                >
                  <span className={styles.wave}>Wave {wave}</span>
                  <strong>Household {hhid}</strong>
                  <span>{residency}</span>
                  <span>{relationship}</span>
                </Link>
              </li>
            ))}
          </ul>
        ) : (
          <p className={styles.empty}>
            No household roster entry recorded in this wave.
          </p>
        )}
      </Panel>
      <SourceFields
        wave={data.filters.wave}
        fields={data.fields}
        exists={data.module_exists}
        search={data.field_search}
        selected={data.selected_module}
        modules={meta.person_modules}
        meta={meta}
        rosterHhid={data.roster_hhid}
        memberships={data.memberships}
      />
    </>
  );
}
