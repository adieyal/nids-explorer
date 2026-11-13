"use client";
import {
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  type MouseEvent,
} from "react";
import { useNavigate } from "@/features/shell";
import type { Family, FamilyLayout } from "@/lib/api";

const colors: Record<Family["links"][number]["kind"], string> = {
  mother: "#17634f",
  father: "#39779a",
  married: "#9b4a75",
  cohabiting: "#9b4a75",
  partner: "#8c7138",
  head: "#87958a",
};
const edgeKey = (edge: { kind: string; source: number; target: number }) =>
  `${edge.kind}-${edge.source}-${edge.target}`;

export function FamilyDiagram({
  layout,
  family,
  urls,
  focusPid,
  minHeight,
}: {
  layout: FamilyLayout;
  family: Family;
  urls: Record<string, string>;
  focusPid?: number;
  minHeight?: number;
}) {
  const navigate = useNavigate(),
    host = useRef<HTMLDivElement>(null),
    previous = useRef(new Map<string, DOMRect>()),
    markerId = useId();
  const people = useMemo(
    () => new Map(family.nodes.map((node) => [node.pid, node])),
    [family.nodes],
  );
  const relationships = useMemo(
    () => new Map(family.links.map((edge) => [edgeKey(edge), edge])),
    [family.links],
  );
  useLayoutEffect(() => {
    const chart = host.current;
    if (!chart) return;
    const focus = focusPid
      ? chart.querySelector(`#family-person-${focusPid}`)
      : null;
    if (focus && chart.scrollWidth > chart.clientWidth) {
      const bounds = focus.getBoundingClientRect(),
        outer = chart.getBoundingClientRect();
      chart.scrollLeft +=
        bounds.left - outer.left - (chart.clientWidth - bounds.width) / 2;
    }
    const nodes = chart.querySelectorAll<SVGGElement>("g[data-person-id]");
    if (!matchMedia("(prefers-reduced-motion: reduce)").matches) {
      for (const node of nodes) {
        const before = previous.current.get(node.dataset.personId ?? ""),
          after = node.getBoundingClientRect();
        node.classList.toggle(
          "family-entering",
          previous.current.size > 0 && !before,
        );
        node.animate(
          before
            ? [
                {
                  transform: `translate(${before.left - after.left}px,${before.top - after.top}px)`,
                },
                { transform: "translate(0,0)" },
              ]
            : [{ opacity: 0 }, { opacity: 1 }],
          { duration: 180, easing: "ease-out" },
        );
      }
    }
    previous.current = new Map(
      Array.from(nodes, (node) => [
        node.dataset.personId ?? "",
        node.getBoundingClientRect(),
      ]),
    );
    return () => {
      previous.current = new Map(
        Array.from(nodes, (node) => [
          node.dataset.personId ?? "",
          node.getBoundingClientRect(),
        ]),
      );
    };
  }, [layout, focusPid]);
  function openPerson(event: MouseEvent<HTMLDivElement>) {
    if (
      event.button !== 0 ||
      event.metaKey ||
      event.ctrlKey ||
      event.altKey ||
      event.shiftKey
    )
      return;
    const target = event.target;
    if (!(target instanceof Element)) return;
    const url = target.closest("a")?.getAttribute("href");
    if (url?.startsWith("/people/")) {
      event.preventDefault();
      navigate(url);
    }
  }
  return (
    <div
      ref={host}
      className="family-diagram"
      style={minHeight ? { minHeight } : undefined}
      data-focus-person={focusPid}
      tabIndex={0}
      role="region"
      aria-label="Scrollable family diagram"
      onClick={openPerson}
    >
      {layout.nodes.length ? (
        <svg
          xmlns="http://www.w3.org/2000/svg"
          width={layout.width}
          height={layout.height}
          viewBox={`0 0 ${layout.width} ${layout.height}`}
          role="group"
          aria-label="Recorded household parent, child and partner relationships"
        >
          <defs>
            <style>{`.node a:hover rect,.node a:focus rect{stroke:#17634f;stroke-width:2.5}.family-entering rect{stroke:#26825a;stroke-width:3}`}</style>
            {(["mother", "father"] satisfies Array<"mother" | "father">).map(
              (kind) => (
                <marker
                  key={kind}
                  id={`${markerId}-${kind}`}
                  viewBox="0 0 10 10"
                  refX="0"
                  refY="5"
                  markerWidth="7"
                  markerHeight="7"
                  orient="auto"
                  markerUnits="userSpaceOnUse"
                >
                  <path d="M0 0L10 5L0 10Z" fill={colors[kind]} />
                </marker>
              ),
            )}
          </defs>
          <g className="graph" transform={layout.transform}>
            {layout.links.map((geometry) => {
              const edge = relationships.get(edgeKey(geometry));
              if (!edge)
                throw new Error(
                  "Family layout refers to an unknown relationship.",
                );
              const parent = edge.kind === "mother" || edge.kind === "father";
              const partner =
                edge.kind === "married" ||
                edge.kind === "cohabiting" ||
                edge.kind === "partner";
              const showLabel =
                focusPid === undefined ||
                !["mother", "father", "head"].includes(edge.kind);
              return (
                <g
                  key={edgeKey(edge)}
                  id={`family-link-${edgeKey(edge)}`}
                  className="edge"
                  data-source={edge.source}
                  data-target={edge.target}
                  data-kind={edge.kind}
                  data-label={edge.label}
                >
                  <title>
                    {edge.evidence
                      .map(
                        (reading) =>
                          `${reading.person}: ${reading.field} = ${reading.raw}`,
                      )
                      .join("; ")}
                  </title>
                  <path
                    d={geometry.path}
                    fill="none"
                    stroke={colors[edge.kind]}
                    strokeWidth={partner ? 2.4 : 1.7}
                    strokeDasharray={
                      edge.kind === "head"
                        ? "2 4"
                        : partner && edge.kind !== "married"
                          ? "5 4"
                          : undefined
                    }
                    markerEnd={
                      parent ? `url(#${markerId}-${edge.kind})` : undefined
                    }
                  />
                  {showLabel &&
                    geometry.label_x !== null &&
                    geometry.label_y !== null && (
                      <text
                        x={geometry.label_x}
                        y={geometry.label_y}
                        fontFamily="Arial"
                        fontSize={10}
                        textAnchor="middle"
                        fill={colors[edge.kind]}
                      >
                        {edge.label}
                      </text>
                    )}
                </g>
              );
            })}
            {layout.nodes.map((geometry) => {
              const node = people.get(geometry.pid);
              if (!node)
                throw new Error("Family layout refers to an unknown person.");
              const url = urls[String(node.pid)];
              if (node.indexed && !url)
                throw new Error("Indexed family person has no history URL.");
              const focused = node.pid === focusPid,
                outside = !node.in_selection;
              const symbol =
                node.gender === "Male"
                  ? "♂"
                  : node.gender === "Female"
                    ? "♀"
                    : "◇";
              const age = node.age === null ? "—" : `${node.age}y`;
              const centre = geometry.x + geometry.width / 2;
              let residency =
                node.residency === "Roster: No"
                  ? "Non-resident"
                  : node.residency;
              if (!node.in_selection) residency = "Outside current filter";
              const status =
                residency +
                (node.marital_status !== "Not recorded"
                  ? ` · ${node.marital_status}`
                  : "");
              const description = `${node.gender}; ${node.age === null ? "Age not recorded" : `${node.age} years`}; ${node.head_role}; ${node.residency}; Marital: ${node.marital_status}`;
              const card = (
                <>
                  <rect
                    x={geometry.x}
                    y={geometry.y}
                    width={geometry.width}
                    height={geometry.height}
                    rx={12}
                    fill={focused ? "#e0efe5" : outside ? "#faf9f4" : "#f3f7f2"}
                    stroke={focused ? "#17634f" : "#b5c5ba"}
                    strokeWidth={focused ? 2.5 : 1}
                    strokeDasharray={outside ? "5 4" : undefined}
                  />
                  <text
                    x={centre}
                    y={geometry.y + 18.3}
                    fontFamily="Arial"
                    textAnchor="middle"
                    fill="#203e31"
                  >
                    <tspan fontSize={16}>{symbol}</tspan>
                    <tspan fontSize={12}> </tspan>
                    <tspan fontSize={12} fontWeight="bold">
                      {node.pid}
                      {node.in_roster ? ` · ${age}` : ""}
                    </tspan>
                  </text>
                  {node.in_roster ? (
                    <>
                      <text
                        x={centre}
                        y={geometry.y + 35.3}
                        fontFamily="Arial"
                        fontSize={11}
                        textAnchor="middle"
                        fill="#203e31"
                      >
                        {node.head_role}
                      </text>
                      <text
                        x={centre}
                        y={geometry.y + 48.5}
                        fontFamily="Arial"
                        fontSize={10}
                        textAnchor="middle"
                        fill="#586d60"
                      >
                        {status}
                      </text>
                    </>
                  ) : (
                    <text
                      x={centre}
                      y={geometry.y + geometry.height - 8.5}
                      fontFamily="Arial"
                      fontSize={10}
                      textAnchor="middle"
                      fill="#586d60"
                    >
                      Outside roster
                    </text>
                  )}
                </>
              );
              return (
                <g
                  key={node.pid}
                  id={`family-person-${node.pid}`}
                  className="node"
                  data-person-id={node.pid}
                  data-roster-member={
                    node.in_roster && node.in_selection ? "true" : "false"
                  }
                >
                  {node.indexed ? (
                    <a
                      href={url}
                      role="link"
                      tabIndex={0}
                      aria-label={`Open person ${node.pid} history`}
                      aria-description={description}
                    >
                      <title>{`Person ${node.pid}; ${description}`}</title>
                      {card}
                    </a>
                  ) : (
                    <g>
                      <title>{`Person ${node.pid}; ${description}; PID not indexed in the downloaded data`}</title>
                      {card}
                    </g>
                  )}
                </g>
              );
            })}
          </g>
        </svg>
      ) : (
        <p className="empty">
          No people in this roster view. Try everyone listed.
        </p>
      )}
    </div>
  );
}
export function FamilyEvidence({ family }: { family: Family }) {
  return (
    <>
      {family.notes.length > 0 && (
        <ul className="family-notes">
          {family.notes.map((note) => (
            <li key={note}>{note}</li>
          ))}
        </ul>
      )}
      <details className="family-evidence">
        <summary>Relationship evidence and unlinked records</summary>
        <p>
          No couple is inferred from shared children. Conflicting parent IDs are
          retained separately. No relationship is carried in from another wave.
        </p>
        <div className="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Person</th>
                <th>Field</th>
                <th>Raw code</th>
                <th>Recorded response</th>
              </tr>
            </thead>
            <tbody>
              {family.readings.map((reading, index) => (
                <tr key={`${reading.person}-${reading.field}-${index}`}>
                  <td>{reading.person}</td>
                  <td>
                    <code>{reading.field}</code>
                  </td>
                  <td>{reading.raw}</td>
                  <td>
                    {reading.relationship.label}
                    {reading.relationship.pid
                      ? ` · ${reading.relationship.pid}`
                      : ""}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
    </>
  );
}
export function FamilyLegend() {
  return (
    <div className="family-legend">
      <span className="family-mother">Mother → child</span>
      <span className="family-father">Father → child</span>
      <span className="family-married">Married</span>
      <span className="family-cohabiting">Living together</span>
      <span className="family-partner">Partner · status not established</span>
      <span className="family-head">Reported relation to head</span>
    </div>
  );
}
