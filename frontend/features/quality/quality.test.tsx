import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import flagsFixture from "../../../tests/fixtures/phase7/timeline_flags.json";
import peopleFixture from "../../../tests/fixtures/phase7/quality_people.json";
import qualityFixture from "../../../tests/fixtures/phase7/quality.json";
import { backendJson } from "@/lib/backend";
import { formatNumber as n } from "@/ui";
import {
  flagPeopleSchema,
  loadFlagPeople,
  loadQuality,
  personFlagSchema,
  qualitySchema,
  raiseFlags,
  type FlagDefinition,
} from "./api";
import { FlagList } from "./components/FlagList";
import { FlagPeople } from "./components/FlagPeople";
import { PersonFlags } from "./components/PersonFlags";
import { QualitySummary } from "./components/QualitySummary";

vi.mock("@/lib/backend", async (original) => ({
  ...(await original<typeof import("@/lib/backend")>()),
  backendJson: vi.fn(),
}));

const definitions: FlagDefinition[] = [
  {
    key: "education_regressed",
    title: "Education went down",
    description: "A later wave reports less education than an earlier one.",
    rule: "flag education_regressed \"Education went down\" = person where\n  exists waves a < b: education_rank@a > education_rank@b",
    concept: "highest_education",
  },
  {
    key: "reported_gender_changed",
    title: "Reported gender changed",
    description: "Two waves report different genders.",
    rule: "flag reported_gender_changed …",
    concept: "reported_gender",
  },
  {
    key: "birth_year_shifted",
    title: "Reported birth year moved by more than a year",
    description: "Two waves report birth years more than a year apart.",
    rule: "flag birth_year_shifted …",
    concept: "reported_birth_year",
  },
];
const quality = qualitySchema.parse(qualityFixture);
const people = flagPeopleSchema.parse(peopleFixture);
const selection = new URLSearchParams("wave=1&cohort=c1&f=age%3A0..14");

// The links of some markup, as URLs.
const links = (html: string) =>
  [...html.matchAll(/href="(\/[^"]*)"/g)].map(
    ([, target]) => new URL(target.replaceAll("&amp;", "&"), "http://app"),
  );

const backend = vi.mocked(backendJson);
beforeEach(() => backend.mockReset());

describe("the data-quality payloads", () => {
  it("parse the P7-0 fixtures", () => {
    expect(quality.size).toBe(31141);
    expect(quality.flags.map((flag) => flag.key)).toEqual([
      "education_regressed",
      "reported_gender_changed",
      "birth_year_shifted",
    ]);
    expect(people.total).toBe(3514);
    expect(people.people[0]).toEqual([301016, [[1, 4], [2, 4], [3, 4]]]);
    const flags = flagsFixture.flags.map((flag) => personFlagSchema.parse(flag));
    expect(flags[0].pairs).toEqual([[1, 2], [1, 3], [1, 4]]);
    expect(flags[0].cells).toEqual(["grade_1", "no_schooling", "no_schooling", "no_schooling"]);
  });

  it("reject a wave outside 1–4, a missing count and a flag with fewer than four cells", () => {
    expect(() =>
      flagPeopleSchema.parse({ ...peopleFixture, people: [[301016, [[1, 5]]]] }),
    ).toThrow();
    expect(() => qualitySchema.parse({ size: 1, flags: [{ key: "a", flagged: 1 }] })).toThrow();
    expect(() =>
      personFlagSchema.parse({ ...flagsFixture.flags[0], cells: ["grade_1"] }),
    ).toThrow();
  });
});

describe("the loaders", () => {
  it("send only the scope to /quality", async () => {
    backend.mockResolvedValue(quality);
    await loadQuality(new URLSearchParams("wave=1&cohort=c1&f=age%3A0..14&flag=x&page=3&vs=c2"));
    expect(backend.mock.calls[0][0]).toBe("/quality?wave=1&cohort=c1&f=age%3A0..14");
  });

  it("ask for a page of a flag's people, and none for the first", async () => {
    backend.mockResolvedValue(people);
    await loadFlagPeople(new URLSearchParams("wave=1&flag=education_regressed"), "education_regressed", 1);
    await loadFlagPeople(new URLSearchParams("wave=1"), "education_regressed", 2);
    expect(backend.mock.calls.map(([path]) => path)).toEqual([
      "/quality/education_regressed/people?wave=1",
      "/quality/education_regressed/people?wave=1&page=2",
    ]);
  });

  it("add each flag's title and rule, and refuse a flag the catalogue lacks", () => {
    const [flag] = raiseFlags(definitions, [personFlagSchema.parse(flagsFixture.flags[0])]);
    expect(flag.title).toBe("Education went down");
    expect(flag.rule).toContain("education_rank@a > education_rank@b");
    expect(() => raiseFlags([], [personFlagSchema.parse(flagsFixture.flags[0])])).toThrow(
      "Unknown data check education_regressed",
    );
  });
});

describe("FlagList", () => {
  const html = renderToStaticMarkup(
    <FlagList definitions={definitions} quality={quality} selection={selection} />,
  );

  it("shows each flag's title, count of those checked, and rule", () => {
    for (const { title, rule } of definitions) {
      expect(html).toContain(title);
      expect(html).toContain(rule.split("\n")[0].replaceAll('"', "&quot;"));
    }
    expect(html).toContain(`${n(3514)} of ${n(25774)} people checked (13.6%)`);
    expect(html).toContain(`${n(14)} of ${n(25464)} people checked`);
    expect(html).toContain("<pre");
    expect(html).toContain(`${n(31141)} people in the selection`);
    expect(html).toContain("unweighted");
  });

  it("links to each flag's people, keeping the scope", () => {
    const targets = links(html);
    expect(targets.map((t) => t.searchParams.get("flag"))).toEqual(
      definitions.map((d) => d.key),
    );
    for (const target of targets) {
      expect(target.pathname).toBe("/quality");
      expect(target.searchParams.get("cohort")).toBe("c1");
      expect(target.searchParams.get("wave")).toBe("1");
      expect(target.searchParams.get("f")).toBe("age:0..14");
    }
  });

  it("does not divide by nobody checked", () => {
    const empty = { size: 0, flags: quality.flags.map((flag) => ({ ...flag, flagged: 0, checked: 0 })) };
    expect(
      renderToStaticMarkup(
        <FlagList definitions={definitions} quality={empty} selection={selection} />,
      ),
    ).toContain("0 of 0 people checked</p>");
  });

  it("refuses a flag the counts lack", () => {
    expect(() =>
      renderToStaticMarkup(
        <FlagList
          definitions={definitions}
          quality={{ size: 1, flags: [] }}
          selection={selection}
        />,
      ),
    ).toThrow("no count for education_regressed");
  });
});

describe("FlagPeople", () => {
  const html = renderToStaticMarkup(
    <FlagPeople definition={definitions[0]} data={people} selection={selection} />,
  );

  it("lists each person with the waves that disagree, as a link to their page", () => {
    const rows = [...html.matchAll(/<tr><th scope="row"><a href="([^"]*)"[^>]*>(\d+)<\/a><\/th><td>(.*?)<\/td>/g)];
    expect(rows).toHaveLength(40);
    expect(rows[0][2]).toBe("301016");
    expect(rows[0][3]).toBe("W1 and W4, W2 and W4, W3 and W4");
    expect(rows[1][3]).toBe("W1 and W2");
    const first = new URL(rows[0][1].replaceAll("&amp;", "&"), "http://app");
    expect(first.pathname).toBe("/people/301016");
    expect(first.searchParams.get("cohort")).toBe("c1");
  });

  it("pages forward from the first page and keeps the flag", () => {
    expect(html).toContain(`Page 1 of ${n(88)} · ${n(3514)} people`);
    const paging = links(html).filter((t) => t.pathname === "/quality");
    expect(paging).toHaveLength(1);
    expect(paging[0].searchParams.get("page")).toBe("2");
    expect(paging[0].searchParams.get("flag")).toBe("education_regressed");
    expect(html).not.toContain("Previous");
  });

  it("offers both directions in the middle and says so when no one is raised", () => {
    const middle = renderToStaticMarkup(
      <FlagPeople definition={definitions[0]} data={{ ...people, page: 2 }} selection={selection} />,
    );
    expect(middle).toContain("Previous");
    expect(middle).toContain("Next");
    const none = renderToStaticMarkup(
      <FlagPeople
        definition={definitions[0]}
        data={{ ...people, total: 0, pages: 1, people: [] }}
        selection={selection}
      />,
    );
    expect(none).toContain("This check raised no one");
    expect(none).not.toContain("<table");
  });
});

describe("QualitySummary", () => {
  const html = renderToStaticMarkup(
    <QualitySummary definitions={definitions} quality={quality} selection={selection} />,
  );

  it("counts the people each check flagged", () => {
    expect(html).toContain(`Education went down: ${n(3514)}`);
    expect(html).toContain(`Reported gender changed: ${n(14)}`);
    expect(html).toContain(`Reported birth year moved by more than a year: ${n(55)}`);
  });

  it("links to the checks with the selection", () => {
    const [target] = links(html);
    expect(target.pathname).toBe("/quality");
    expect(target.searchParams.get("cohort")).toBe("c1");
    expect(target.searchParams.get("wave")).toBe("1");
    expect(target.searchParams.has("flag")).toBe(false);
  });
});

describe("PersonFlags", () => {
  const concepts = {
    highest_education: {
      title: "Highest education",
      kind: "category" as const,
      unit: "",
      states: [
        { key: "grade_1", label: "Grade 1" },
        { key: "no_schooling", label: "No schooling" },
      ],
    },
  };
  const describe_ = (key: string) => {
    const concept = concepts[key as keyof typeof concepts];
    if (!concept) throw new Error(`no ${key}`);
    return concept;
  };
  const raised = (flag: unknown) => raiseFlags(definitions, [personFlagSchema.parse(flag)]);

  it("reads a pair list as a run of values, joining equal readings", () => {
    const html = renderToStaticMarkup(
      <PersonFlags flags={raised(flagsFixture.flags[0])} describe={describe_} />,
    );
    expect(html).toContain("<strong>Education went down</strong>: Grade 1 (W1) → No schooling (W2, W3, W4)");
    expect(html).toContain("What this checks");
    expect(html).toContain("education_rank@a &gt; education_rank@b");
  });

  it("names only the waves in a pair", () => {
    const html = renderToStaticMarkup(
      <PersonFlags
        flags={raised({
          ...flagsFixture.flags[0],
          pairs: [[2, 4]],
          cells: ["grade_1", "grade_1", "no_schooling", "no_schooling"],
        })}
        describe={describe_}
      />,
    );
    expect(html).toContain(": Grade 1 (W2) → No schooling (W4)");
  });

  it("renders nothing without flags and refuses a flagged wave that has no value", () => {
    expect(renderToStaticMarkup(<PersonFlags flags={[]} describe={describe_} />)).toBe("");
    expect(() =>
      renderToStaticMarkup(
        <PersonFlags
          flags={raised({ ...flagsFixture.flags[0], pairs: [[1, 2]], cells: ["grade_1", null, null, null] })}
          describe={describe_}
        />,
      ),
    ).toThrow("its reading there is empty");
  });
});
