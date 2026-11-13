"use client";
import { useEffect, useMemo, useRef, useState, type FormEvent, type MouseEvent } from "react";
import { useNavigate } from "@/features/shell";
import { jsonRequest } from "@/lib/api";
import { Button, Field, SegmentedControl, TextInput, formatNumber } from "@/ui";
import { MISSING } from "@/ui/charts";
import { peopleSchema } from "../api";
import { BAND_HEAD, dotAt, dotLayout, dotPosition, type DotLayout } from "../dots";
import { backendQuery, trajectoryHref } from "../params";
import type { StateView } from "../states";
import styles from "./DotDiagram.module.css";

type Hover = { path: number; x: number; y: number };
type Trace =
  | { pid: number; path: number | null }
  | { error: string };

// The Individuals view: one dot per person per wave on a canvas that fits the
// panel width (see dots.ts). Dots are coloured by their state in a reference
// wave (wave 4 at first), so mixing shows. Hovering a dot names its path group; clicking lists
// its people (`at` for all four waves). Tracing a person ID highlights that
// person's path group. `query` is the page's URL query, for links and tracing.
export function DotDiagram({
  states,
  paths,
  baseline,
  query,
}: {
  states: StateView[];
  paths: [number, number, number, number, number][];
  baseline: number;
  query: string;
}) {
  const navigate = useNavigate(),
    host = useRef<HTMLDivElement>(null),
    canvas = useRef<HTMLCanvasElement>(null),
    [width, setWidth] = useState(0),
    // Where people end up colours the dots; a wave-4 baseline looks back to wave 1.
    [reference, setReference] = useState(baseline < 4 ? 4 : 1),
    [hover, setHover] = useState<Hover | null>(null),
    [pid, setPid] = useState(""),
    [trace, setTrace] = useState<Trace | null>(null);
  const input = useMemo(
    () => paths.map(([a, b, c, d, count]) => ({ states: [a, b, c, d], count })),
    [paths],
  );
  const layout = useMemo(
    () => (width > 0 ? dotLayout(input, states.length, width) : null),
    [input, states.length, width],
  );
  const traced = trace && "pid" in trace ? trace.path : null,
    focus = hover?.path ?? traced;

  useEffect(() => {
    const element = host.current;
    if (!element) return;
    const observer = new ResizeObserver(([entry]) =>
      setWidth(Math.floor(entry.contentRect.width)),
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    const element = canvas.current;
    if (!element || !layout) return;
    draw(element, layout, states, reference - 1, focus ?? null);
  }, [layout, states, reference, focus]);

  const label = (path: number) =>
    layout
      ? layout.paths[path].states.map((s) => states[s]?.label ?? s).join(" → ")
      : "";
  const pathHref = (path: number) =>
    trajectoryHref(new URLSearchParams(query), {
      at: layout!.paths[path].states.map((s, w) => ({ wave: w + 1, state: states[s].key })),
    });
  const locate = (event: MouseEvent<HTMLCanvasElement>) => {
    const bounds = event.currentTarget.getBoundingClientRect(),
      x = event.clientX - bounds.left,
      y = event.clientY - bounds.top;
    return layout ? { found: dotAt(layout, x, y), x, y } : null;
  };

  async function traceSubmit(event: FormEvent) {
    event.preventDefault();
    const wanted = Number(pid.trim());
    if (!Number.isInteger(wanted) || wanted <= 0) {
      setTrace({ error: "Enter a person ID, a whole number." });
      return;
    }
    const search = backendQuery(new URLSearchParams(query));
    search.set("pid", String(wanted));
    try {
      const found = peopleSchema.parse(
        await jsonRequest(`/api/trajectories/people?${search}`),
      );
      const person = found.people[0];
      setTrace({
        pid: wanted,
        path:
          person && layout
            ? layout.paths.findIndex((p) => p.states.every((s, w) => s === person[1][w]))
            : null,
      });
    } catch (error) {
      setTrace({ error: error instanceof Error ? error.message : "Tracing failed." });
    }
  }

  return (
    <div className={styles.dots}>
      <div className={styles.controls}>
        <span className={styles.colour}>
          <span className={styles.colourLabel}>Colour by state in</span>
          <SegmentedControl
            name="reference"
            label="Colour by state in wave"
            value={reference}
            onChange={setReference}
            options={[1, 2, 3, 4].map((w) => ({ value: w, label: `W${w}` }))}
          />
        </span>
        <form className={styles.trace} onSubmit={traceSubmit}>
          <Field label="Trace person ID">
            <TextInput
              inputMode="numeric"
              value={pid}
              onChange={(event) => setPid(event.target.value)}
              placeholder="e.g. 301234"
            />
          </Field>
          <Button type="submit" size="sm">
            Trace
          </Button>
        </form>
      </div>
      {trace ? (
        <p className={styles.status} role="status">
          {"error" in trace
            ? trace.error
            : trace.path === null || trace.path < 0
              ? `Person ${trace.pid} is not in this cohort.`
              : `Person ${trace.pid}: ${label(trace.path)}. ${formatNumber(layout!.paths[trace.path].count)} people share this path.`}
        </p>
      ) : null}
      <div className={styles.heads} aria-hidden="true">
        {[1, 2, 3, 4].map((w) => (
          <span key={w}>
            W{w}
            {w === baseline ? <span className={styles.baseline}> baseline</span> : null}
          </span>
        ))}
      </div>
      <div
        ref={host}
        className={styles.plot}
        style={{ height: layout ? layout.height : undefined }}
      >
        {layout?.bands.map((band) => (
          <span
            key={band.state}
            className={styles.band}
            style={{ top: band.top, height: BAND_HEAD }}
          >
            {states[band.state]?.label}
          </span>
        ))}
        <canvas
          ref={canvas}
          className={styles.canvas}
          role="img"
          aria-label={`One dot per person per wave, ${formatNumber(input.reduce((n, p) => n + p.count, 0))} people. The table below lists the path groups.`}
          onMouseMove={(event) => {
            const at = locate(event);
            setHover(at?.found ? { path: at.found.path, x: at.x, y: at.y } : null);
          }}
          onMouseLeave={() => setHover(null)}
          onClick={(event) => {
            const at = locate(event);
            if (at?.found) navigate(pathHref(at.found.path), { scroll: false });
          }}
          style={{ cursor: hover ? "pointer" : undefined }}
        />
        {hover && layout ? (
          <div
            className={styles.tooltip}
            style={{
              left: Math.min(hover.x + 12, Math.max(0, width - 240)),
              top: hover.y + 14,
            }}
          >
            <strong>{formatNumber(layout.paths[hover.path].count)} people</strong>
            <span>{label(hover.path)}</span>
            <span className={styles.hint}>Click to list them</span>
          </div>
        ) : null}
      </div>
    </div>
  );
}

// Paints every dot; with a focused path group, the others recede.
function draw(
  element: HTMLCanvasElement,
  layout: DotLayout,
  states: StateView[],
  reference: number,
  focus: number | null,
) {
  const ratio = window.devicePixelRatio || 1,
    width = element.parentElement?.clientWidth ?? 0;
  element.width = Math.round(width * ratio);
  element.height = Math.round(layout.height * ratio);
  element.style.width = `${width}px`;
  element.style.height = `${layout.height}px`;
  const context = element.getContext("2d");
  if (!context) return;
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.clearRect(0, 0, width, layout.height);
  const size = layout.size;
  layout.groups.forEach((column, wave) =>
    layout.bands.forEach((band) => {
      for (const group of column[band.state]) {
        const view = states[layout.paths[group.path].states[reference]];
        context.globalAlpha = focus === null || focus === group.path ? 1 : 0.18;
        for (let i = 0; i < group.count; i++) {
          const { x, y } = dotPosition(layout, wave, band, group.start + i);
          if (view?.kind === "no_evidence") {
            // A hollow neutral mark, as in the legend.
            context.fillStyle = MISSING;
            context.fillRect(x, y, size, size);
            if (size >= 3) context.clearRect(x + 1, y + 1, size - 2, size - 2);
          } else {
            context.fillStyle = view?.fill ?? MISSING;
            context.fillRect(x, y, size, size);
          }
        }
      }
    }),
  );
  context.globalAlpha = 1;
}
