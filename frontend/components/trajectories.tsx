"use client";
import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  href,
  type Filters,
  type State,
  type Trajectories,
} from "@/lib/api";
import { number } from "./ui";
const colors: Record<State, string> = {
  employed: "#2c795b",
  unemployed: "#ba7848",
  inactive: "#7b8bb0",
  deceased: "#846779",
  not_recorded: "#b1b6a4",
  no_evidence: "#d0d5cf",
};
interface Dot {
  pid: number;
  wave: number;
  state: State;
  x: number;
  y: number;
  color: string;
}
export default function TrajectoryChart({
  data,
  labels,
  filters,
  params,
  followWave,
  selectedState,
}: {
  data: Trajectories;
  labels: Record<State, string>;
  filters: Filters;
  // The selection's `wave` and `f=` filters, carried to the person page.
  params: URLSearchParams;
  followWave: number;
  selectedState: State | null;
}) {
  const canvas = useRef<HTMLCanvasElement>(null),
    dots = useRef<Dot[]>([]);
  const [reference, setReference] = useState(filters.wave),
    [person, setPerson] = useState(""),
    [selected, setSelected] = useState<Set<number> | null>(null),
    [message, setMessage] = useState(""),
    [hover, setHover] = useState<Dot | null>(null);
  const [transitionWave, setTransitionWave] = useState(data.waves[0] ?? 1),
    [source, setSource] = useState<State>("employed"),
    [target, setTarget] = useState<State>("unemployed");
  const people = useMemo(
    () => new Map(data.people.map((person) => [person.pid, person])),
    [data.people],
  );
  const personData = people.get(Number(person)),
    selectedPerson =
      selected?.size === 1 && personData && selected.has(personData.pid)
        ? personData
        : null;
  const layout = useMemo(() => {
    const counts = data.states.map((state) =>
      Math.max(
        ...data.waves.map(
          (_, index) =>
            data.people.filter((person) => person.states[index] === state)
              .length,
        ),
        0,
      ),
    );
    const columns = 65,
      pitch = 2.3,
      tops: number[] = [];
    let bottom = 45;
    for (const count of counts) {
      tops.push(bottom);
      bottom += Math.max(95, Math.ceil(count / columns) * pitch + 48);
    }
    const positions: Dot[] = [],
      referenceIndex = data.waves.indexOf(reference);
    data.waves.forEach((wave, index) => {
      const slots = new Map<State, number>();
      for (const person of data.people) {
        const state = person.states[index];
        if (!state) continue;
        const row = data.states.indexOf(state),
          slot = slots.get(state) ?? 0;
        slots.set(state, slot + 1);
        positions.push({
          pid: person.pid,
          wave,
          state,
          x: 190 + index * 220 + (slot % columns) * pitch,
          y: tops[row] + 35 + Math.floor(slot / columns) * pitch,
          color: colors[person.states[referenceIndex] ?? state],
        });
      }
    });
    return {
      positions,
      tops,
      width: 190 + data.waves.length * 220,
      height: bottom + 15,
    };
  }, [data, reference]);
  useEffect(() => {
    const element = canvas.current,
      context = element?.getContext("2d");
    if (!element || !context) return;
    const ratio = window.devicePixelRatio || 1;
    element.width = layout.width * ratio;
    element.height = layout.height * ratio;
    element.style.width = `${layout.width}px`;
    element.style.height = `${layout.height}px`;
    context.scale(ratio, ratio);
    dots.current = layout.positions;
    context.font = "600 14px sans-serif";
    context.fillStyle = "#203e31";
    data.waves.forEach((wave, index) =>
      context.fillText(`Wave ${wave}`, 190 + index * 220, 25),
    );
    data.states.forEach((state, index) => {
      context.fillStyle = colors[state];
      context.fillRect(8, layout.tops[index] + 12, 8, 8);
      context.fillStyle = "#203e31";
      context.font = "12px sans-serif";
      const title = labels[state].replace(" (strict + discouraged)", "");
      const words = title.split(" ");
      let line = "",
        y = layout.tops[index] + 22;
      for (const word of words) {
        if (context.measureText(line + " " + word).width > 150) {
          context.fillText(line, 23, y);
          line = word;
          y += 16;
        } else line += (line ? " " : "") + word;
      }
      context.fillText(line, 23, y);
    });
    if (selected) {
      const paths = new Map<number, Dot[]>();
      for (const dot of layout.positions)
        if (selected.has(dot.pid)) {
          const path = paths.get(dot.pid) ?? [];
          path.push(dot);
          paths.set(dot.pid, path);
        }
      for (const path of paths.values()) {
        context.strokeStyle = path[0]?.color ?? "#17634f";
        context.globalAlpha = selected.size === 1 ? 1 : 0.4;
        context.lineWidth = selected.size === 1 ? 2 : 1;
        context.beginPath();
        path.forEach((dot, index) => {
          if (!index) context.moveTo(dot.x, dot.y);
          else {
            const previous = path[index - 1];
            context.bezierCurveTo(
              previous.x + 100,
              previous.y,
              dot.x - 100,
              dot.y,
              dot.x,
              dot.y,
            );
          }
        });
        context.stroke();
      }
    }
    for (const dot of layout.positions) {
      const active = !selected || selected.has(dot.pid);
      context.globalAlpha = active ? 0.8 : 0.14;
      context.fillStyle = dot.color;
      context.beginPath();
      context.arc(
        dot.x,
        dot.y,
        active && selected?.size === 1 ? 3.5 : 1,
        0,
        2 * Math.PI,
      );
      context.fill();
    }
    context.globalAlpha = 1;
    context.font = "11px sans-serif";
    for (const [index, wave] of data.waves.entries())
      for (const [row, state] of data.states.entries()) {
        const count = data.people.filter(
          (person) => person.states[index] === state,
        ).length;
        context.fillStyle = "#203e31";
        context.fillText(
          `${number(count)} people`,
          190 + index * 220,
          layout.tops[row] + 20,
        );
      }
  }, [layout, data, labels, selected]);
  function trace(pid = Number(person)) {
    if (!people.has(pid)) {
      setMessage("This ID is not in the original cohort.");
      return;
    }
    setPerson(String(pid));
    setSelected(new Set([pid]));
    setMessage(`Tracing person ${pid} across all four waves.`);
  }
  function traceTransition() {
    const index = data.waves.indexOf(transitionWave),
      ids = new Set(
        data.people
          .filter(
            (person) =>
              person.states[index] === source &&
              person.states[index + 1] === target,
          )
          .map((person) => person.pid),
      );
    setSelected(ids);
    setMessage(
      `${number(ids.size)} people: ${labels[source]} in wave ${transitionWave} → ${labels[target]} in wave ${transitionWave + 1}. Their complete paths are highlighted.`,
    );
  }
  function hit(x: number, y: number) {
    let best: Dot | null = null,
      distance = 20;
    for (const dot of dots.current) {
      const delta = (x - dot.x) ** 2 + (y - dot.y) ** 2;
      if (delta < distance) {
        best = dot;
        distance = delta;
      }
    }
    return best;
  }
  return (
    <section
      className="trajectory-section"
      aria-label="People moving between groups"
    >
      <h2>People moving between groups</h2>
      <p>
        One dot per person in each wave. Choose a person or transition to trace
        their complete path. All original people remain represented.
      </p>
      <div className="trajectory-controls">
        <label>
          Colour people by reference wave
          <select
            value={reference}
            onChange={(event) => setReference(Number(event.target.value))}
          >
            {data.waves.map((wave) => (
              <option key={wave} value={wave}>
                Wave {wave}
              </option>
            ))}
          </select>
        </label>
        <label>
          Trace person ID
          <input
            inputMode="numeric"
            value={person}
            list="trajectory-person-options"
            onChange={(event) => setPerson(event.target.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") trace();
            }}
          />
          <datalist id="trajectory-person-options">
            {data.people
              .filter((item) => String(item.pid).startsWith(person))
              .slice(0, 8)
              .map((item) => (
                <option key={item.pid} value={item.pid} />
              ))}
          </datalist>
        </label>
        <button onClick={() => trace()}>Trace person</button>
        <button
          className="secondary"
          onClick={() => {
            setSelected(null);
            setPerson("");
            setMessage("");
          }}
        >
          Show everyone
        </button>
      </div>
      <div className="trajectory-controls">
        <label>
          Transition between waves
          <select
            value={transitionWave}
            onChange={(event) => setTransitionWave(Number(event.target.value))}
          >
            {data.waves.slice(0, -1).map((wave) => (
              <option key={wave} value={wave}>
                Wave {wave} → {wave + 1}
              </option>
            ))}
          </select>
        </label>
        <label>
          From group
          <select
            value={source}
            onChange={(event) => {
              const state = data.states.find(
                (state) => state === event.target.value,
              );
              if (state) setSource(state);
            }}
          >
            {data.states.map((state) => (
              <option key={state} value={state}>
                {labels[state]}
              </option>
            ))}
          </select>
        </label>
        <label>
          To group
          <select
            value={target}
            onChange={(event) => {
              const state = data.states.find(
                (state) => state === event.target.value,
              );
              if (state) setTarget(state);
            }}
          >
            {data.states.map((state) => (
              <option key={state} value={state}>
                {labels[state]}
              </option>
            ))}
          </select>
        </label>
        <button onClick={traceTransition}>Trace this transition</button>
      </div>
      <p role="status">
        {message ||
          `All ${number(data.people.length)} original people shown at every wave.`}
      </p>
      <p>
        Colours show each person&apos;s group in wave {reference}, retained
        across every wave.
      </p>
      <div className="trajectory-legend">
        {data.states.map((state) => (
          <span key={state}>
            <i style={{ backgroundColor: colors[state] }} />
            {labels[state]}
          </span>
        ))}
      </div>
      {selectedPerson && (
        <div>
          <Link
            prefetch={false}
            href={href(`/people/${selectedPerson.pid}`, params, {
              cohort_wave: filters.wave,
              wave: followWave,
              cohort_follow: followWave,
              cohort_state: selectedState ?? "all",
            })}
          >
            Open person {selectedPerson.pid} ↗
          </Link>
          <p>
            {selectedPerson.states
              .map(
                (state, index) => `Wave ${data.waves[index]}: ${labels[state]}`,
              )
              .join(" → ")}
          </p>
        </div>
      )}
      <div
        className="trajectory-scroll"
        data-rendered-people={data.people.length}
        data-selected-people={selected?.size ?? data.people.length}
      >
        <canvas
          ref={canvas}
          aria-label="Person dots across waves. Use the person ID and transition controls for keyboard access."
          onPointerMove={(event) => {
            const bounds = event.currentTarget.getBoundingClientRect();
            setHover(
              hit(event.clientX - bounds.left, event.clientY - bounds.top),
            );
          }}
          onPointerLeave={() => setHover(null)}
          onClick={(event) => {
            const bounds = event.currentTarget.getBoundingClientRect(),
              dot = hit(
                event.clientX - bounds.left,
                event.clientY - bounds.top,
              );
            if (dot) trace(dot.pid);
          }}
        />
      </div>
      <p className="dot-caption" role="status">
        {hover
          ? `Person ${hover.pid} · Wave ${hover.wave} · ${labels[hover.state]} · Click to trace`
          : "Hover a dot to inspect a person. On a phone, scroll the diagram sideways."}
      </p>
    </section>
  );
}
