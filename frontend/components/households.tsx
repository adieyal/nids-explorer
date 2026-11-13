"use client";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { selectionQuery } from "@/features/filters";
import {
  href,
  waveSchema,
  type View,
  type Changes,
  type Family,
} from "@/lib/api";
import { FamilyDiagram, FamilyEvidence, FamilyLegend } from "./family";
import { Heading, money, number, QueryLink, SourceFields, Stats } from "./ui";
// Tallest layout shown for this residency view, so changing wave never
// resizes the diagram. Matches the legacy 560px cap for large households.
const DIAGRAM_CHROME = 50, // padding, border and a horizontal scrollbar
  DIAGRAM_MIN = 200,
  DIAGRAM_MAX = 560;
const reservedHeight = (
  snapshots: View<"person_households">["data"]["snapshots"],
  residents: string,
) =>
  Math.min(
    DIAGRAM_MAX,
    Math.max(
      DIAGRAM_MIN,
      DIAGRAM_CHROME +
        Math.max(
          ...snapshots
            .filter((item) => item.residents === residents)
            .map((item) => item.layout.height),
        ),
    ),
  );
export function HouseholdStory({ view }: { view: View<"person_households"> }) {
  const { data } = view,
    search = useSearchParams(),
    params = new URLSearchParams(search),
    base = selectionQuery(data.filters.wave, params);
  const parsedWave = waveSchema.safeParse(
    Number(params.get("wave") ?? data.filters.wave),
  );
  const wave = parsedWave.success ? parsedWave.data : data.filters.wave,
    residents = params.get("residents") ?? "0";
  const observation = data.history.find((item) => item.wave === wave);
  const requested = params.get("hhid"),
    chosen =
      observation?.households.find((item) => String(item.hhid) === requested) ??
      (!requested && observation?.households.length === 1
        ? observation.households[0]
        : undefined);
  const snapshot = data.snapshots.find(
    (item) =>
      item.wave === wave &&
      item.hhid === chosen?.hhid &&
      item.residents === residents,
  );
  const remembered = useRef(new Map<number, number>()),
    previous = useRef<typeof snapshot>(undefined);
  const [changes, setChanges] = useState<{
    summary: string;
    added: Family["nodes"];
    removed: Family["nodes"];
    updated: Family["nodes"];
    addedLinks: Family["links"];
    removedLinks: Family["links"];
    fromWave: number | null;
    fromHhid: number | null;
    fromResidents: string | null;
  }>({
    summary:
      "Comparing the people and relationships recorded in each snapshot.",
    added: [],
    removed: [],
    updated: [],
    addedLinks: [],
    removedLinks: [],
    fromWave: null,
    fromHhid: null,
    fromResidents: null,
  });
  const path = `/people/${data.pid}/households`;
  const select = useCallback(
    (nextWave: number, changes: Changes = {}) => {
      const next = data.history.find((item) => item.wave === nextWave);
      if (!next) return;
      const saved = remembered.current.get(nextWave),
        hhid =
          saved && next.households.some((item) => item.hhid === saved)
            ? saved
            : null;
      window.history.pushState(
        null,
        "",
        href(path, new URLSearchParams(window.location.search), {
          wave: nextWave,
          hhid,
          ...changes,
        }) + "#household-snapshot",
      );
    },
    [data.history, path],
  );
  useEffect(() => {
    if (chosen) remembered.current.set(wave, chosen.hhid);
  }, [wave, chosen]);
  useEffect(() => {
    const before = previous.current;
    previous.current = snapshot;
    if (!before || !snapshot) {
      setChanges({
        summary: snapshot
          ? `Showing the household in wave ${wave}; no displayed family to compare.`
          : observation?.households.length && !chosen
            ? `Choose a household in wave ${wave} to compare its structure.`
            : `No household association is recorded in wave ${wave}.`,
        added: [],
        removed: [],
        updated: [],
        addedLinks: [],
        removedLinks: [],
        fromWave: null,
        fromHhid: null,
        fromResidents: null,
      });
      return;
    }
    if (before === snapshot) return;
    const oldIds = new Set(before.family.nodes.map((node) => node.pid)),
      newIds = new Set(snapshot.family.nodes.map((node) => node.pid));
    const added = snapshot.family.nodes.filter((node) => !oldIds.has(node.pid)),
      removed = before.family.nodes.filter((node) => !newIds.has(node.pid));
    const updated = snapshot.family.nodes.filter((node) => {
      const old = before.family.nodes.find((item) => item.pid === node.pid);
      return old && JSON.stringify(old) !== JSON.stringify(node);
    });
    const identity = (edge: Family["links"][number]) =>
      `${edge.kind}-${edge.source}-${edge.target}`;
    const oldEdges = new Set(before.family.links.map(identity)),
      newEdges = new Set(snapshot.family.links.map(identity));
    const addedLinks = snapshot.family.links.filter(
        (edge) => !oldEdges.has(identity(edge)),
      ),
      removedLinks = before.family.links.filter(
        (edge) => !newEdges.has(identity(edge)),
      );
    setChanges({
      summary: `Wave ${before.wave} → ${wave}: ${added.length} newly shown · ${removed.length} no longer shown · ${updated.length} records updated · ${addedLinks.length} links added / ${removedLinks.length} removed`,
      added,
      removed,
      updated,
      addedLinks,
      removedLinks,
      fromWave: before.wave,
      fromHhid: before.hhid,
      fromResidents: before.residents,
    });
  }, [snapshot, wave, observation, chosen]);
  useEffect(() => {
    function keydown(event: KeyboardEvent) {
      if (
        !["ArrowLeft", "ArrowRight"].includes(event.key) ||
        event.altKey ||
        event.ctrlKey ||
        event.metaKey ||
        event.shiftKey ||
        (event.target instanceof Element &&
          event.target.closest(
            'input,select,textarea,summary,[contenteditable="true"]',
          ))
      )
        return;
      const next = wave + (event.key === "ArrowRight" ? 1 : -1);
      event.preventDefault();
      select(next);
    }
    document.addEventListener("keydown", keydown);
    return () => document.removeEventListener("keydown", keydown);
  }, [wave, select]);
  function localLink(
    event: React.MouseEvent<HTMLAnchorElement>,
    nextWave: number,
    changes: Changes = {},
  ) {
    if (
      event.button ||
      event.metaKey ||
      event.ctrlKey ||
      event.altKey ||
      event.shiftKey
    )
      return;
    event.preventDefault();
    select(nextWave, changes);
  }
  if (!parsedWave.success)
    return <p role="alert">Choose a wave from 1 to 4.</p>;
  if (!["0", "1"].includes(residents))
    return <p role="alert">Choose residents or everyone listed.</p>;
  if (requested && !chosen)
    return (
      <p role="alert">
        Choose one of this person&apos;s recorded households in the selected
        wave.
      </p>
    );
  return (
    <div
      className="household-story"
      data-household-story
      data-person-id={data.pid}
      data-wave={wave}
      data-hhid={chosen?.hhid ?? ""}
    >
      <div className="breadcrumbs">
        <Link
          prefetch={false}
          href={href(`/people/${data.pid}`, params, {
            hhid: null,
            residents: null,
          })}
        >
          Back to person {data.pid}
        </Link>
      </div>
      <Heading
        eyebrow={`A household story · following person ${data.pid}`}
        title="This household through the waves"
      >
        Change the wave to see how the people and family relationships changed.
      </Heading>
      <details
        className="household-history-records"
        open={!!observation && observation.households.length > 1 && !chosen}
      >
        <summary>Recorded household IDs and residency across waves</summary>
        <p>
          Household IDs belong to a single wave. Roster and link-file
          associations remain separate evidence.
        </p>
        <div className="household-history-grid">
          {data.history.map((item) => (
            <article
              className={`household-wave ${wave === item.wave ? "selected" : ""}`}
              key={item.wave}
            >
              <a
                className="household-wave-heading"
                href={href(path, params, { wave: item.wave, hhid: null })}
                onClick={(event) => localLink(event, item.wave)}
              >
                Wave {item.wave}
              </a>
              <p>{item.outcome}</p>
              {item.households.map((household) => (
                <a
                  className="household-history-choice"
                  key={household.hhid}
                  href={href(path, params, {
                    wave: item.wave,
                    hhid: household.hhid,
                  })}
                  onClick={(event) =>
                    localLink(event, item.wave, { hhid: household.hhid })
                  }
                >
                  <strong>Household {household.hhid}</strong>
                  <span>
                    {household.residency} · {household.relationship}
                  </span>
                  <small>
                    {household.link_file ? "Link file" : "Roster only"} ·{" "}
                    {household.resident_count} residents ·{" "}
                    {household.roster_count} listed
                  </small>
                </a>
              ))}
              {!item.households.length && (
                <p>No household association recorded.</p>
              )}
            </article>
          ))}
        </div>
      </details>
      <div id="household-snapshot">
        <nav
          className="segmented household-wave-controls"
          aria-label="Household snapshot wave"
        >
          {data.history.map((item) => (
            <a
              key={item.wave}
              href={href(path, params, { wave: item.wave, hhid: null })}
              aria-current={wave === item.wave ? "true" : undefined}
              onClick={(event) => localLink(event, item.wave)}
            >
              Wave {item.wave}
            </a>
          ))}
        </nav>
        <p className="household-key-hint">
          Use ← and → to change waves. Click a person for their history.
        </p>
        <div className="household-changes" role="status" aria-live="polite">
          <p>{changes.summary}</p>
          {changes.added.length +
            changes.removed.length +
            changes.updated.length +
            changes.addedLinks.length +
            changes.removedLinks.length >
            0 && (
            <details>
              <summary>See what changed</summary>
              {[
                { label: "Newly shown", nodes: changes.added },
                { label: "No longer shown", nodes: changes.removed },
                { label: "Updated records", nodes: changes.updated },
              ]
                .filter((group) => group.nodes.length)
                .map((group) => (
                  <p key={group.label}>
                    {group.label}:{" "}
                    {group.nodes.map((node, index) => (
                      <span key={node.pid}>
                        {index ? ", " : ""}
                        <Link
                          prefetch={false}
                          href={href(
                            `/people/${node.pid}`,
                            base,
                            {
                              ...data.navigation_context,
                              wave:
                                group.label === "No longer shown"
                                  ? changes.fromWave
                                  : wave,
                              from_household:
                                group.label === "No longer shown"
                                  ? changes.fromHhid
                                  : (chosen?.hhid ?? null),
                              from_wave:
                                group.label === "No longer shown"
                                  ? changes.fromWave
                                  : wave,
                              from_residents:
                                group.label === "No longer shown"
                                  ? changes.fromResidents
                                  : residents,
                            },
                          )}
                        >
                          Person {node.pid}
                        </Link>
                      </span>
                    ))}
                  </p>
                ))}
              {[
                { label: "Links added", links: changes.addedLinks },
                { label: "Links no longer shown", links: changes.removedLinks },
              ]
                .filter((group) => group.links.length)
                .map((group) => (
                  <div key={group.label}>
                    <p>{group.label}</p>
                    <ul>
                      {group.links.map((link) => (
                        <li key={`${link.kind}-${link.source}-${link.target}`}>
                          {link.source} → {link.target}: {link.label}
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
            </details>
          )}
        </div>
        {chosen ? (
          <>
            <div className="section-heading">
              <div>
                <p className="eyebrow">
                  Recorded household {chosen.hhid} · person {data.pid}
                </p>
                <h2>This household in wave {wave}</h2>
              </div>
              {chosen.available && (
                <Link
                  prefetch={false}
                  className="button secondary"
                  href={href(`/households/${wave}/${chosen.hhid}`, params, {
                    wave: null,
                    hhid: null,
                    residents,
                  })}
                >
                  Open full household
                </Link>
              )}
            </div>
            <p>
              Person {data.pid}: <strong>{chosen.residency}</strong> ·{" "}
              {chosen.relationship}. The green outlined card follows this
              person.
            </p>
            <nav className="segmented" aria-label="Family roster view">
              {[
                ["1", "Residents only"],
                ["0", "Everyone listed"],
              ].map(([value, label]) => (
                <a
                  key={value}
                  aria-current={residents === value ? "true" : undefined}
                  href={href(path, params, { residents: value })}
                  onClick={(event) =>
                    localLink(event, wave, {
                      residents: value,
                      hhid: chosen.hhid,
                    })
                  }
                >
                  {label}
                </a>
              ))}
            </nav>
            <FamilyLegend />
            {snapshot && (
              <>
                <FamilyDiagram
                  layout={snapshot.layout}
                  family={snapshot.family}
                  urls={Object.fromEntries(
                    snapshot.family.nodes
                      .filter((node) => node.indexed)
                      .map((node) => [
                        String(node.pid),
                        href(`/people/${node.pid}`, base, {
                          ...data.navigation_context,
                          wave: snapshot.wave,
                          from_household: snapshot.hhid,
                          from_wave: snapshot.wave,
                          from_residents: snapshot.residents,
                        }),
                      ]),
                  )}
                  focusPid={data.pid}
                  minHeight={reservedHeight(data.snapshots, snapshot.residents)}
                />
                <FamilyEvidence family={snapshot.family} />
              </>
            )}
          </>
        ) : (
          <div className="empty">
            <h2>
              {observation?.households.length
                ? `Choose a household in wave ${wave}`
                : `No household recorded in wave ${wave}`}
            </h2>
            <p>
              {observation?.households.length
                ? "More than one association is recorded. Choose one above; no single household is assumed."
                : `${observation?.outcome}. An earlier household is not carried forward into a gap.`}
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
export function Household({ view }: { view: View<"household"> }) {
  const { data, meta } = view,
    { filters, wave, hhid } = data,
    search = useSearchParams(),
    params = selectionQuery(filters.wave, new URLSearchParams(search)),
    personContext = {
      from_household: hhid,
      from_wave: wave,
      from_residents: data.residency,
    };
  return (
    <>
      <div className="breadcrumbs">
        <Link prefetch={false} href={href("/", params)}>
          Back to overview
        </Link>
      </div>
      <Heading
        eyebrow={`Household snapshot · wave ${wave}`}
        title={`Household ${hhid}`}
      >
        This ID identifies a household within one wave. Follow people to explore
        continuity.
      </Heading>
      <Stats
        items={[
          ["Resident roster entries", number(data.resident_count)],
          ["Everyone roster-listed", number(data.total_members)],
          ["Derived resident count", number(data.record[0])],
          [
            "Monthly household income",
            money(data.record[1]),
            `Nominal monthly rand, full imputations · income source: ${data.record[2]}`,
          ],
        ]}
      />
      <h2>Family structure</h2>
      <FamilyLegend />
      <FamilyDiagram
        layout={data.layout}
        family={data.family}
        urls={Object.fromEntries(
          data.family.nodes
            .filter((node) => node.indexed)
            .map((node) => [
              String(node.pid),
              href(`/people/${node.pid}`, params, personContext),
            ]),
        )}
      />
      <FamilyEvidence family={data.family} />
      <section>
        <div className="section-heading">
          <h2>Household members</h2>
          <nav className="segmented" aria-label="Roster residency">
            <QueryLink changes={{ residents: 1 }}>
              Residents ({data.resident_count})
            </QueryLink>
            <QueryLink changes={{ residents: 0 }}>
              Everyone listed ({data.total_members})
            </QueryLink>
          </nav>
        </div>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Person ID</th>
                <th>Age</th>
                <th>Gender</th>
                <th>Residency</th>
                <th>Relationship to head</th>
                <th>Partner</th>
              </tr>
            </thead>
            <tbody>
              {data.members.map((member) => (
                <tr key={member.pid}>
                  <td>
                    <Link
                      prefetch={false}
                      className="record-link"
                      href={href(
                        `/people/${member.pid}`,
                        params,
                        personContext,
                      )}
                    >
                      {member.pid} ↗
                    </Link>
                    <Link
                      prefetch={false}
                      className="cell-note"
                      href={href(`/people/${member.pid}/households`, params, {
                        ...personContext,
                        hhid,
                        residents: data.residency,
                        domain: "family",
                      })}
                    >
                      Households across waves
                    </Link>
                    <Link
                      prefetch={false}
                      className="cell-note"
                      href={href(`/people/${member.pid}`, params, {
                        ...personContext,
                        module: "household_membership",
                        roster_hhid: hhid,
                      })}
                    >
                      Inspect roster
                    </Link>
                  </td>
                  <td>{number(member.age)}</td>
                  <td>{member.gender}</td>
                  <td>{member.residency}</td>
                  <td>{member.relationship}</td>
                  <td>
                    {member.partner.pid && member.partner.indexed ? (
                      <Link
                        prefetch={false}
                        href={href(
                          `/people/${member.partner.pid}`,
                          params,
                          personContext,
                        )}
                      >
                        {member.partner.pid}
                      </Link>
                    ) : (
                      (member.partner.pid ?? member.partner.label)
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>
      <section>
        <h2>Connected household snapshots</h2>
        <p>
          Links show shared residents, not a permanent household identity or
          proof of a common address.
        </p>
        <div className="transition-grid">
          {data.transitions.map((edge) => {
            const incoming = edge.to_wave === wave,
              otherWave = incoming ? edge.from_wave : edge.to_wave,
              otherId = incoming ? edge.from_hhid : edge.to_hhid;
            return (
              <article
                className="transition"
                key={`${edge.from_wave}-${edge.from_hhid}-${edge.to_hhid}`}
              >
                <p className="eyebrow">
                  {incoming ? "Previous" : "Next"} snapshot · wave {otherWave}
                </p>
                <h3>
                  <Link
                    prefetch={false}
                    href={href(`/households/${otherWave}/${otherId}`, params, {
                      wave: otherWave,
                    })}
                  >
                    Household {otherId} ↗
                  </Link>
                </h3>
                <strong>{edge.shared} shared residents</strong>
                <p>
                  {edge.shared} of {edge.origin_size} origin residents
                  <br />
                  {edge.shared} of {edge.destination_size} destination residents
                </p>
                <details>
                  <summary>People connecting them</summary>
                  {edge.people.map((pid) => (
                    <Link
                      prefetch={false}
                      className="pid"
                      key={pid}
                      href={href(`/people/${pid}`, params, personContext)}
                    >
                      {pid}{" "}
                    </Link>
                  ))}
                </details>
              </article>
            );
          })}
        </div>
        {!data.transitions.length && (
          <p className="empty">
            No adjacent-wave resident overlap recorded. Individual histories can
            contain gaps.
          </p>
        )}
      </section>
      <SourceFields
        wave={data.filters.wave}
        fields={data.fields}
        exists={data.module_exists}
        search={data.field_search}
        selected={data.selected_module}
        modules={meta.household_modules}
        meta={meta}
      />
    </>
  );
}
