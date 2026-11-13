"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { selectionQuery } from "@/features/filters";
import { href, type View } from "@/lib/api";
import { Heading, number, SourceFields } from "./ui";
export default function PersonProfile({ view }: { view: View<"person"> }) {
  const { data, meta } = view,
    params = new URLSearchParams(useSearchParams()),
    base = selectionQuery(data.filters.wave, params),
    cohort = data.navigation_context,
    path = `/people/${data.pid}`;
  return (
    <>
      <div className="breadcrumbs">
        {data.from_household && (
          <Link
            prefetch={false}
            href={href(
              `/households/${data.from_wave}/${data.from_household}`,
              base,
              { wave: data.from_wave, residents: data.from_residents },
            )}
          >
            Back to household {data.from_household} (wave {data.from_wave})
          </Link>
        )}
        {cohort.cohort_wave && (
          <Link
            prefetch={false}
            href={href(
              "/cohort",
              selectionQuery(Number(cohort.cohort_wave), params),
              {
                follow_wave: cohort.cohort_follow,
                state: cohort.cohort_state,
              },
            )}
          >
            Back to cohort
          </Link>
        )}
        {!data.from_household && !cohort.cohort_wave && (
          <Link prefetch={false} href={href("/", base)}>
            Back to overview
          </Link>
        )}
      </div>
      <Heading
        eyebrow="Individual history"
        title={`Person ${data.pid}`}
        action={
          <Link
            prefetch={false}
            className="button secondary"
            href={href(`${path}/households`, params, {
              module: null,
              field: null,
              hhid: null,
              residents: 0,
            })}
          >
            Households across waves
          </Link>
        }
      >
        One person, across four waves. Select a wave to inspect the record.
      </Heading>
      <div className="timeline" aria-label="Person across waves">
        {data.history.map((observation) => (
          <Link
            prefetch={false}
            key={observation.wave}
            href={href(path, params, {
              wave: observation.wave,
              roster_hhid: null,
            })}
            className={`wave-card ${observation.wave === data.filters.wave ? "selected" : ""}`}
            aria-current={
              observation.wave === data.filters.wave ? "true" : undefined
            }
          >
            <span className="eyebrow">Wave {observation.wave}</span>
            <strong>
              {observation.person
                ? `${observation.person.age ?? "Unknown"} years`
                : "No wave evidence"}
            </strong>
            <span>
              {observation.person?.outcome ??
                "No individual, administrative or roster record."}
            </span>
            <span>{observation.person?.education}</span>
            <small>
              {observation.person?.hhid
                ? `Household ${observation.person.hhid}`
                : "No link-file household"}
            </small>
          </Link>
        ))}
      </div>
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
      <section id="domains">
        <nav className="domain-nav" aria-label="Indicator domains">
          {Object.entries(data.domains).map(([key, definition]) => (
            <Link
              prefetch={false}
              key={key}
              aria-current={key === data.selected_domain ? "page" : undefined}
              href={href(path, params, { domain: key }) + "#domains"}
            >
              {definition.title}
            </Link>
          ))}
        </nav>
        <div className="section-heading">
          <div>
            <h2>{data.domains[data.selected_domain].title}</h2>
            <p>{data.domains[data.selected_domain].description}</p>
          </div>
          <span className="tag">Same-wave sample context</span>
        </div>
        <p className="comparison-note">
          {meta.active_cohort
            ? `Comparisons use saved cohort “${meta.active_cohort.name}” with usable values in the same wave.`
            : "Comparisons use the full same-wave dataset with usable values."}{" "}
          These are unweighted. Household indicators compare households once
          each.
          {data.context_hhid && (
            <>
              {" "}
              Household context ({data.context_source}):{" "}
              <Link
                prefetch={false}
                href={href(
                  `/households/${data.filters.wave}/${data.context_hhid}`,
                  base,
                )}
              >
                {data.context_hhid}
              </Link>
              .
            </>
          )}
        </p>
        <div className="indicator-grid">
          {data.indicator_cards.map((card) => (
            <article className="indicator-card" key={card.indicator.title}>
              <header>
                <h3>{card.indicator.title}</h3>
                <p className="indicator-value">{card.value}</p>
                <p className="indicator-unit">{card.indicator.unit}</p>
              </header>
              {card.numeric?.percentile != null && (
                <>
                  <div className="rank-heading">
                    <span>Sample position</span>
                    <strong>
                      Percentile {card.numeric.percentile.toFixed(1)}
                    </strong>
                  </div>
                  <div
                    className="percentile-graphic"
                    role="img"
                    aria-label={`Percentile ${card.numeric.percentile.toFixed(1)} of ${number(card.numeric.count)} usable values. Midpoint rank for ties.`}
                  >
                    <div className="percentile-track">
                      <i />
                      <i />
                      <i />
                      <i />
                      <span
                        className="percentile-marker"
                        style={{ left: `${card.numeric.percentile}%` }}
                      />
                    </div>
                    <div className="percentile-axis">
                      <span>0</span>
                      <span>25</span>
                      <span>50</span>
                      <span>75</span>
                      <span>100</span>
                    </div>
                  </div>
                  <div className="rank-breakdown">
                    <span>
                      {(
                        (100 * card.numeric.below) /
                        card.numeric.count
                      ).toFixed(1)}
                      % below
                    </span>
                    <span>
                      {(
                        (100 * card.numeric.equal) /
                        card.numeric.count
                      ).toFixed(1)}
                      % same
                    </span>
                    <span>
                      {(
                        (100 * card.numeric.above) /
                        card.numeric.count
                      ).toFixed(1)}
                      % above
                    </span>
                  </div>
                </>
              )}
              {card.numeric && (
                <p>
                  Sample median <strong>{card.median_display}</strong>
                </p>
              )}
              {card.same_percent != null && (
                <p>
                  <strong>{card.same_percent.toFixed(1)}%</strong> have the same
                  recorded response
                </p>
              )}
              {card.categories.map((bar) => (
                <div
                  className={`category-row ${bar.current ? "is-current" : ""}`}
                  key={bar.label}
                >
                  <div className="category-label">
                    <span>
                      {bar.label}
                      {bar.current && <b className="you-tag">This person</b>}
                    </span>
                    <strong>{bar.percent.toFixed(1)}%</strong>
                  </div>
                  <div className="category-track">
                    <i style={{ width: `${bar.percent}%` }} />
                  </div>
                </div>
              ))}
              {card.explanation && <p>{card.explanation}</p>}
              <p className="comparison-population">
                {card.population}
                <br />
                {number(card.total - card.excluded)} usable ·{" "}
                {number(card.excluded)} excluded of {number(card.total)}
              </p>
              {card.indicator.note && (
                <p className="indicator-note">{card.indicator.note}</p>
              )}
              {card.variable && (
                <details>
                  <summary>Source and comparison details</summary>
                  <p>
                    <code>{card.variable.source_name}</code> ·{" "}
                    {card.variable.label}
                  </p>
                  <p>
                    Raw current value: <code>{card.raw}</code>
                  </p>
                  <p className="path">{card.variable.source}</p>
                  <p>
                    Percentiles use midpoint ranks for ties. Missing and
                    inapplicable values are excluded, never filled with zero.
                  </p>
                </details>
              )}
            </article>
          ))}
        </div>
      </section>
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
                    prefetch={false}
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
      <section>
        <h2>Roster-listed households</h2>
        <div className="membership-cards">
          {data.memberships.map(([wave, hhid, residency, relationship]) => (
            <Link
              prefetch={false}
              key={`${wave}-${hhid}`}
              className="membership-card"
              href={href(`/households/${wave}/${hhid}`, base, { wave })}
            >
              <span className="eyebrow">Wave {wave}</span>
              <strong>Household {hhid} ↗</strong>
              <span>{residency}</span>
              <span>{relationship}</span>
            </Link>
          ))}
        </div>
        {!data.memberships.length && (
          <p>No household roster entry recorded in this wave.</p>
        )}
      </section>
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
