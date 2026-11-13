import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import peopleFixture from "../../../../tests/fixtures/trajectories/people.json";
import sankeyFixture from "../../../../tests/fixtures/trajectories/sankey.json";
import { peopleSchema, sankeySchema } from "../api";
import { stateViews } from "../states";
import { TrajectoryPeople } from "./TrajectoryPeople";

const people = peopleSchema.parse(peopleFixture),
  states = sankeySchema.parse(sankeyFixture).states,
  views = stateViews(states, { "*missing": "Not recorded", "*deceased": "Recorded deceased", "*no_evidence": "No wave evidence" });

describe("TrajectoryPeople", () => {
  const html = renderToStaticMarkup(
    <TrajectoryPeople
      people={people}
      views={views}
      at={[{ wave: 1, state: states[0].key }, { wave: 2, state: states[1].key }]}
      personHref={(pid) => `/people/${pid}?wave=2`}
      pageHref={(page) => `/cohort?page=${page}`}
      clearHref="/cohort"
    />,
  );

  it("names the selection and lists each person's path with a link", () => {
    expect(html).toContain(`${people.total} people: R0–&lt;2,000 in wave 1, then R2,000–&lt;5,000 in wave 2`);
    const [pid] = people.people[0];
    expect(html).toContain(`href="/people/${pid}?wave=2"`);
    expect(html.match(/href="\/people\//g)).toHaveLength(people.people.length);
  });

  it("pages with previous and next links", () => {
    expect(html).toContain(`href="/cohort?page=${people.page - 1}"`);
    expect(html).toContain(`href="/cohort?page=${people.page + 1}"`);
    expect(html).toContain(`page ${people.page} of ${people.pages}`);
  });
});
