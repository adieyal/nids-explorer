// @vitest-environment jsdom
import { act } from "react";
import { createRoot } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { parseFilter } from "@/features/language";
import type { FilterConcept } from "../labels";
import { FilterEditor } from "./FilterEditor";

const concept: FilterConcept = {
  key: "employment_status",
  title: "Employment status",
  entity: "person",
  kind: "category",
  unit: "",
  states: [{ key: "employed", label: "Employed" }],
};
const render = (text: string | null) =>
  renderToStaticMarkup(
    <FilterEditor
      concept={concept}
      text={text ?? undefined}
      filter={text === null ? null : parseFilter(text)}
      onCommit={() => undefined}
    />,
  );

describe("the chip editor's Whose value", () => {
  it("offers Person, Mother, Father and Partner", () => {
    const html = render(null);
    expect(html).toContain("Whose value");
    for (const label of ["Person", "Mother", "Father", "Partner"]) expect(html).toContain(`>${label}</option>`);
  });

  it("selects the person for a person's own condition", () => {
    expect(render("employment_status:employed")).toContain('<option value="" selected="">Person</option>');
  });

  it("selects the relative of a relative condition", () => {
    expect(render("mother.employment_status:employed@2")).toContain(
      '<option value="mother" selected="">Mother</option>',
    );
  });
});

describe("choosing Whose value", () => {
  it("commits the condition with the relative's prefix, and back to the person's own", () => {
    const commits: string[] = [],
      host = document.createElement("div");
    document.body.append(host);
    const root = createRoot(host);
    act(() =>
      root.render(
        <FilterEditor
          concept={concept}
          text="employment_status:employed"
          filter={parseFilter("employment_status:employed")}
          onCommit={(text) => commits.push(text)}
        />,
      ),
    );
    const whose = [...host.querySelectorAll("select")].find((select) =>
      [...select.options].some((option) => option.value === "mother"),
    )!;
    const choose = (value: string) =>
      act(() => {
        whose.value = value;
        whose.dispatchEvent(new Event("change", { bubbles: true }));
      });
    choose("mother");
    choose("");
    expect(commits).toEqual(["mother.employment_status:employed", "employment_status:employed"]);
    act(() => root.unmount());
    host.remove();
  });
});
