import { renderToStaticMarkup } from "react-dom/server";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BackendError } from "@/lib/backend";
import NewConceptPage from "./page";

const source = vi.hoisted(() => vi.fn());
vi.mock("@/features/concepts", () => ({
  getCopySource: source,
  // Shows what the page hands the form.
  ConceptForm: (props: { copy?: { title: string; definition: string } }) => (
    <p data-copy={JSON.stringify(props.copy ?? null)} />
  ),
}));

const render = async (search: Record<string, string>) =>
  renderToStaticMarkup(await NewConceptPage({ searchParams: Promise.resolve(search) }));
const copyOf = (html: string) =>
  JSON.parse(/data-copy="([^"]*)"/.exec(html)![1].replaceAll("&quot;", '"'));

beforeEach(() => {
  source.mockReset();
});

describe("/concepts/new?from=<key>", () => {
  it("prefills the form with 'Copy of …' and the definition", async () => {
    source.mockResolvedValue({
      key: "event_marriage",
      title: "Married since the previous wave",
      provenance: "curated",
      definition: "marital_status@previous != married and marital_status = married",
    });
    const html = await render({ from: "event_marriage", cohort: "c1" });
    expect(source).toHaveBeenCalledWith("event_marriage");
    expect(copyOf(html)).toEqual({
      title: "Copy of Married since the previous wave",
      definition: "marital_status@previous != married and marital_status = married",
    });
    expect(html).toContain('href="/concepts?cohort=c1"');
  });

  it("opens an empty form without from", async () => {
    expect(copyOf(await render({}))).toBeNull();
    expect(source).not.toHaveBeenCalled();
  });

  it("shows the API's error for a concept it cannot read", async () => {
    source.mockRejectedValue(new BackendError(404, "No concept is called 'nope'."));
    const html = await render({ from: "nope" });
    expect(html).toContain("Could not copy nope");
    expect(html).toContain("No concept is called &#x27;nope&#x27;.");
    expect(html).not.toContain("data-copy");
  });

  it("refuses a concept with no definition, and one that is not curated", async () => {
    source.mockResolvedValue({ key: "age", title: "Age", provenance: "curated", definition: null });
    expect(await render({ from: "age" })).toContain("Only a curated concept with a definition");
    source.mockResolvedValue({ key: "my.x", title: "X", provenance: "user", definition: "age > 1" });
    expect(await render({ from: "my.x" })).toContain("Only a curated concept with a definition");
  });
});
