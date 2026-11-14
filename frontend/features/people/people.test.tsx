import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";
import fixture from "../../../tests/fixtures/trajectories/timeline.json";
import type { Concept } from "@/features/concepts";
import { raiseFlags, type FlagDefinition } from "@/features/quality";
import { timelineSchema, type Timeline } from "./api";
import { PersonTimeline } from "./components/PersonTimeline";

vi.mock("@/features/shell", () => ({ useNavigate: () => () => undefined }));

const definitions: FlagDefinition[] = [
  {
    key: "education_regressed",
    title: "Education went down",
    description: "",
    rule: "flag education_regressed …",
    concept: "highest_education",
  },
  {
    key: "birth_year_shifted",
    title: "Reported birth year moved by more than a year",
    description: "",
    rule: "flag birth_year_shifted …",
    concept: "reported_birth_year",
  },
];
const concept = (key: string, kind: Concept["kind"], states: string[]): Concept => ({
  key,
  title: key === "highest_education" ? "Highest education" : "Reported birth year",
  entity: "person",
  kind,
  unit: "",
  note: "",
  states: states.map((state) => ({ key: state, label: state.replace("_", " ") })),
  waves: [1, 2, 3, 4],
  bindings: [],
});
const catalogue = [
  concept("highest_education", "category", ["grade_5", "grade_7"]),
  concept("reported_birth_year", "number", []),
];
const tabs = [{ id: "finances", name: "Finances", builtin: true, based_on: "finances" as const, concepts: [] }];

function render(timeline: Timeline) {
  return renderToStaticMarkup(
    <PersonTimeline
      timeline={timeline}
      catalogue={catalogue}
      tabs={tabs}
      wave={1}
      path="/people/301047"
      params={new URLSearchParams("cohort=c1&wave=1")}
      householdParams={new URLSearchParams("cohort=c1")}
    />,
  );
}
// The fixture's flags, over only the rows `rows` names: the catalogue here
// describes just the flagged concepts.
function hydrate(wire: typeof fixture, rows: unknown[] = []): Timeline {
  const parsed = timelineSchema.parse({ ...wire, rows });
  return { ...parsed, detail: null, flags: raiseFlags(definitions, parsed.flags) };
}

describe("the person timeline's data checks", () => {
  it("parses the timeline fixture's two flags", () => {
    expect(timelineSchema.parse(fixture).flags.map((flag) => flag.key)).toEqual([
      "education_regressed",
      "birth_year_shifted",
    ]);
  });

  it("shows one strip item per flag, above the grid", () => {
    const html = render(hydrate(fixture));
    const items = [...html.matchAll(/<li class="[^"]*"><p><strong>([^<]*)<\/strong>: ([^<]*)<\/p>/g)];
    expect(items.map(([, title]) => title)).toEqual([
      "Education went down",
      "Reported birth year moved by more than a year",
    ]);
    expect(items[0][2]).toBe("grade 7 (W1) → grade 5 (W2)");
    expect(html.indexOf("Education went down")).toBeLessThan(html.indexOf("<table"));
    expect(html.match(/What this checks/g)).toHaveLength(2);
  });

  it("marks the cells of a flagged concept that is a row, and only those in a pair", () => {
    const html = render(
      hydrate(fixture, [
        { concept: "highest_education", cells: ["grade_7", "grade_5", "grade_5", null] },
      ]),
    );
    const cells = [...html.matchAll(/<a [^>]*data-flagged=""[^>]*>(.*?)<\/a>/g)];
    expect(cells.map(([, text]) => text)).toEqual([
      "grade 7<span class=\"sr-only\">, flagged: education went down</span>",
      "grade 5<span class=\"sr-only\">, flagged: education went down</span>",
    ]);
    expect(html.match(/data-flagged/g)).toHaveLength(2);
  });

  it("marks nothing and shows no strip without flags", () => {
    const html = render(hydrate({ ...fixture, flags: [] }));
    expect(html).not.toContain("data-flagged");
    expect(html).not.toContain("What this checks");
  });
});
