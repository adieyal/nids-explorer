import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BackendError, backendJson } from "@/lib/backend";
import { loadEventCounts, loadPersonEvents, stateCountsSchema, type EventCountRow } from "./api";
import { EventStrip } from "./components/EventStrip";
import { EventTable } from "./components/EventTable";

vi.mock("@/lib/backend", async (original) => ({
  ...(await original<typeof import("@/lib/backend")>()),
  backendJson: vi.fn(),
}));
vi.mock("@/features/concepts", () => ({
  listConcepts: async () => [
    { key: "event_birth", title: "Born since the previous wave" },
    { key: "event_marriage", title: "Married since the previous wave" },
    { key: "event_job_gained", title: "Started work since the previous wave" },
  ],
}));

// The §11.3 example.
const example = {
  state: "yes",
  size: 31141,
  rows: [
    {
      concept: "event_birth",
      waves: [
        [2, 1566, 28120],
        [3, 1564, 30411],
        [4, 2389, 33902],
      ],
    },
    {
      concept: "event_marriage",
      waves: [
        [2, 309, 18750],
        [3, 570, 19210],
        [4, 713, 21012],
      ],
    },
  ],
};

const backend = vi.mocked(backendJson);
beforeEach(() => {
  backend.mockReset();
});

describe("the §11.3 payload", () => {
  it("parses with the Zod schema", () => {
    const parsed = stateCountsSchema.parse(example);
    expect(parsed.size).toBe(31141);
    expect(parsed.rows[1].waves[2]).toEqual([4, 713, 21012]);
  });

  it("rejects a wave outside 1–4, or more people in the state than observed", () => {
    const row = (wave: number[]) => ({ ...example, rows: [{ concept: "x", waves: [wave] }] });
    expect(() => stateCountsSchema.parse(row([5, 1, 2]))).toThrow();
    expect(() => stateCountsSchema.parse(row([2, 3, 2]))).toThrow();
  });
});

describe("loadEventCounts", () => {
  it("asks for the nine events in state yes, with the cohort, wave and filters", async () => {
    backend.mockResolvedValue(example);
    const search = new URLSearchParams("cohort=c1&vs=c2&wave=3&f=age:13..19&f=gender:female&view=matrix");
    const rows = await loadEventCounts(search);
    const query = new URLSearchParams(String(backend.mock.calls[0][0]).split("?")[1]);
    expect(query.getAll("c")).toHaveLength(9);
    expect(query.get("state")).toBe("yes");
    expect(query.get("cohort")).toBe("c1");
    expect(query.get("wave")).toBe("3");
    expect(query.getAll("f")).toEqual(["age:13..19", "gender:female"]);
    expect(query.has("vs")).toBe(false);
    expect(query.has("view")).toBe(false);
    expect(rows[0]).toEqual({
      concept: "event_birth",
      title: "Born since the previous wave",
      waves: {
        2: { count: 1566, observed: 28120 },
        3: { count: 1564, observed: 30411 },
        4: { count: 2389, observed: 33902 },
      },
    });
  });

  it("shows the API's error when the endpoint is missing", async () => {
    backend.mockRejectedValue(new BackendError(404, "Not found"));
    await expect(loadEventCounts(new URLSearchParams())).rejects.toBeInstanceOf(BackendError);
  });

  it("names an event the catalogue lacks", async () => {
    backend.mockResolvedValue({ ...example, rows: [{ concept: "event_nope", waves: [] }] });
    await expect(loadEventCounts(new URLSearchParams())).rejects.toThrow("event_nope");
  });
});

describe("EventTable", () => {
  const rows: EventCountRow[] = [
    {
      concept: "event_marriage",
      title: "Married since the previous wave",
      waves: { 2: { count: 309, observed: 18750 }, 3: { count: 570, observed: 0 } },
    },
  ];
  const html = renderToStaticMarkup(
    <EventTable rows={rows} selection={new URLSearchParams("cohort=c1&wave=2&f=age:13..19")} />,
  );

  it("shows count and share of observed in each cell, with W2 to W4 heads", () => {
    for (const head of ["W2", "W3", "W4"]) expect(html).toContain(`>${head}<`);
    expect(html).toContain("Married since the previous wave");
    expect(html).toContain("309 · 1.6%");
  });

  it("links a cell to the overview with the scope, the filters and the event", () => {
    expect(html).toContain(
      'href="/?cohort=c1&amp;wave=2&amp;f=age%3A13..19&amp;f=event_marriage%3Ayes%402"',
    );
  });

  it("says why a cell has no number, and has no link for it", () => {
    expect(html).toContain("none observed"); // wave 3
    expect(html).toContain("not collected"); // wave 4
    expect(html.match(/<a /g)).toHaveLength(1);
  });

  it("carries the caption", () => {
    expect(html).toContain(
      "Share of members observed in both waves. Events compare each wave with the previous one.",
    );
  });
});

describe("loadPersonEvents", () => {
  const cells = (...values: unknown[]) => values;
  const timeline = {
    pid: 7,
    domain: "life_events",
    waves: [1, 2, 3, 4].map((wave) => ({ wave, status: "observed", hhid: null })),
    rows: [
      { concept: "event_marriage", cells: cells({ missing: "not_collected" }, "no", "yes", "no") },
      { concept: "event_job_gained", cells: cells({ missing: "not_collected" }, "yes", "no", "yes") },
      { concept: "event_birth", removed: true },
    ],
    concepts: {},
    detail: null,
  };

  it("reads the life_events domain and keeps the yes cells of waves 2–4", async () => {
    backend.mockResolvedValue(timeline);
    const events = await loadPersonEvents("7");
    expect(backend.mock.calls[0][0]).toBe("/people/7/timeline?domain=life_events");
    expect(events.waves).toEqual([
      { wave: 2, events: [{ concept: "event_job_gained", title: "Started work since the previous wave" }] },
      { wave: 3, events: [{ concept: "event_marriage", title: "Married since the previous wave" }] },
      { wave: 4, events: [{ concept: "event_job_gained", title: "Started work since the previous wave" }] },
    ]);
    expect(events.defined).toEqual([
      "Married since the previous wave",
      "Started work since the previous wave",
    ]);
  });
});

describe("EventStrip", () => {
  const scope = new URLSearchParams({ cohort: "c1" });
  const events = {
    waves: [
      {
        wave: 3 as const,
        events: [
          { concept: "event_marriage", title: "Married since the previous wave" },
          { concept: "event_job_gained", title: "Started work since the previous wave" },
        ],
      },
    ],
    defined: ["Married since the previous wave", "Started work since the previous wave"],
  };

  it("lists a wave's events as chips linking to the concept pages, with the scope", () => {
    const html = renderToStaticMarkup(<EventStrip events={events} scope={scope} />);
    expect(html).toContain("W3 · Married since the previous wave");
    expect(html).toContain("W3 · Started work since the previous wave");
    expect(html).toContain('href="/concepts/event_marriage?cohort=c1"');
    expect(html).not.toContain("W2 ·");
    expect(html).not.toContain("No life events recorded");
  });

  it("says so when there are none, and lists how events are defined", () => {
    const html = renderToStaticMarkup(<EventStrip events={{ ...events, waves: [] }} scope={scope} />);
    expect(html).toContain("No life events recorded");
    expect(html).toContain("How events are defined");
    expect(html).toContain("<li>Married since the previous wave</li>");
  });
});
