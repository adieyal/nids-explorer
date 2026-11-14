// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { renderToStaticMarkup } from "react-dom/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import examples from "../../../tests/fixtures/phase5/rules_api.json";
import { BackendError, backendSend } from "@/lib/backend";
import { deleteConcept } from "./actions";
import {
  isUserKey,
  userConceptSchema,
  userConceptSummarySchema,
  type UserConcept,
  type UserConceptSummary,
} from "./api";
import { ConceptDefinition } from "./components/ConceptDefinition";
import { ConceptForm } from "./components/ConceptForm";
import { UserConcepts } from "./components/UserConcepts";

vi.mock("next/cache", () => ({ revalidatePath: vi.fn() }));
vi.mock("next/navigation", () => ({
  redirect: (target: string) => {
    throw new Error(`redirect ${target}`);
  },
}));
vi.mock("@/lib/backend", async (original) => ({
  ...(await original<typeof import("@/lib/backend")>()),
  backendSend: vi.fn(),
}));

// §8.2 examples: a listing row of a concept that checks and of one that no
// longer does, and the concept detail of each.
const okRow = {
  key: "my.income_per_capita",
  title: "Income per resident",
  kind: "money",
  unit: "per month per resident",
  entity: "household",
  waves: [1, 2, 3, 4],
  status: "ok",
  issues: [],
  updated: "2026-11-13T09:00:00Z",
};
const invalidRow = {
  key: "my.dependency",
  title: "Dependency ratio",
  kind: null,
  unit: null,
  entity: null,
  waves: [],
  status: "invalid",
  issues: [{ message: "no concept is called 'household_workers'", concept: "household_workers", start: 0, end: 17 }],
  updated: "2026-11-13T09:05:00Z",
};
const okDetail = {
  key: "my.income_per_capita",
  title: "Income per resident",
  unit: "per month per resident",
  note: "",
  kind: "money",
  entity: "household",
  states: [],
  waves: [1, 2, 3, 4],
  provenance: "user",
  definition: "household_income / household_residents",
  status: "ok",
  issues: [],
};
const invalidDetail = {
  ...okDetail,
  key: "my.dependency",
  title: "Dependency ratio",
  unit: null,
  kind: null,
  entity: null,
  waves: [],
  definition: "household_workers / household_residents",
  status: "invalid",
  issues: invalidRow.issues,
};

describe("the §8.2 payloads", () => {
  it("parse with the Zod schemas", () => {
    expect(userConceptSummarySchema.parse(okRow).kind).toBe("money");
    expect(userConceptSummarySchema.parse(invalidRow).issues[0].concept).toBe("household_workers");
    expect(userConceptSchema.parse(okDetail).status).toBe("ok");
    expect(userConceptSchema.parse(invalidDetail).kind).toBeNull();
  });

  it("reject a row with a missing field, and an ok concept without a kind", () => {
    const { status: _, ...partial } = okRow;
    expect(userConceptSummarySchema.safeParse(partial).success).toBe(false);
    expect(userConceptSchema.safeParse({ ...okDetail, kind: null }).success).toBe(false);
  });

  it("tell user keys from the others", () => {
    expect(isUserKey("my.teen_worker")).toBe(true);
    expect(isUserKey(examples.concept_detail.key)).toBe(true);
    expect(isUserKey("household_income")).toBe(false);
  });
});

describe("Your concepts", () => {
  const render = (rows: unknown[]) =>
    renderToStaticMarkup(
      <UserConcepts
        concepts={rows.map((row) => userConceptSummarySchema.parse(row)) satisfies UserConceptSummary[]}
        scope={new URLSearchParams()}
      />,
    );

  it("shows each concept's status and an invalid one's issues", () => {
    const html = render([okRow, invalidRow]);
    expect(html).toContain("Your concepts");
    expect(html).toContain('href="/concepts/my.income_per_capita"');
    expect(html).toContain('data-status="ok">OK<');
    expect(html).toContain('data-status="invalid">Needs repair<');
    expect(html).toContain("household_workers: no concept is called &#x27;household_workers&#x27;");
    expect(html).toContain('href="/concepts/new"');
  });

  it("says so when there are none", () => {
    expect(render([])).toContain("You have no concepts yet.");
  });
});

describe("ConceptDefinition", () => {
  it("shows the definition, and why an invalid concept needs repair", () => {
    const html = renderToStaticMarkup(
      <ConceptDefinition concept={userConceptSchema.parse(invalidDetail)} />,
    );
    expect(html).toContain("household_workers / household_residents");
    expect(html).toContain("This concept needs repair");
    expect(html).toContain("household_workers: no concept is called");
  });
});

describe("deleteConcept", () => {
  const form = (key: string) => {
    const data = new FormData();
    data.set("key", key);
    return data;
  };

  it("names the concepts that read it when the API refuses with 409", async () => {
    vi.mocked(backendSend).mockRejectedValueOnce(
      new BackendError(409, "my.base is read by my.y, my.z.", [], "concept_in_use"),
    );
    const state = await deleteConcept({ status: "idle" }, form("my.base"));
    expect(state).toEqual({
      status: "failed",
      message: "my.base is read by my.y, my.z. Change or delete those concepts first.",
      issues: [],
    });
  });

  it("sends DELETE and goes to the list", async () => {
    vi.mocked(backendSend).mockResolvedValueOnce(undefined);
    await expect(deleteConcept({ status: "idle" }, form("my.base"))).rejects.toThrow(
      "redirect /concepts",
    );
    expect(backendSend).toHaveBeenLastCalledWith("/concepts/my.base", "DELETE", undefined, expect.anything());
  });

  it("refuses a key that is not a user concept's", async () => {
    await expect(deleteConcept({ status: "idle" }, form("household_income"))).rejects.toThrow();
  });
});

// The editor checks 300 ms after the last change (features/rules does not
// export its constant).
const CHECK_DELAY_MS = 300;

describe("ConceptForm", () => {
  let root: Root, host: HTMLDivElement;
  const bodies: { definition: string; key: string | null }[] = [];
  const render = (concept?: UserConcept, copy?: { title: string; definition: string }) =>
    act(() => root.render(<ConceptForm concept={concept} copy={copy} />));

  beforeEach(() => {
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    bodies.length = 0;
    vi.stubGlobal(
      "fetch",
      vi.fn((_: string, init: RequestInit) => {
        bodies.push(JSON.parse(String(init.body)));
        return Promise.resolve(new Response(JSON.stringify(examples.concept_check_ok)));
      }),
    );
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);
  });

  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it("checks an edited concept's definition with its own key, and shows what was inferred", async () => {
    render(userConceptSchema.parse(okDetail));
    const submit = host.querySelector<HTMLButtonElement>("button[type=submit]")!;
    expect(submit.disabled).toBe(true);
    await act(async () => vi.advanceTimersByTime(CHECK_DELAY_MS));
    expect(bodies).toEqual([
      { definition: "household_income / household_residents", key: "my.income_per_capita" },
    ]);
    expect(submit.disabled).toBe(false);
    const inferred = host.querySelector("dl")!.textContent;
    expect(inferred).toContain("Money");
    expect(inferred).toContain("per month per resident");
    expect(inferred).toContain("Household");
    expect(inferred).toContain("1, 2, 3, 4");
    expect(host.querySelector<HTMLInputElement>("input[name=key]")!.value).toBe("my.income_per_capita");
  });

  it("starts a new concept from a copy: its title and definition filled in, checked as new", async () => {
    const definition = "marital_status@previous != married and marital_status = married";
    render(undefined, { title: "Copy of Married since the previous wave", definition });
    expect(host.querySelector<HTMLInputElement>("input[name=title]")!.value).toBe(
      "Copy of Married since the previous wave",
    );
    expect(host.querySelector<HTMLInputElement>("input[name=definition]")!.value).toBe(definition);
    expect(host.querySelector<HTMLInputElement>("input[name=key]")!.value).toBe("");
    await act(async () => vi.advanceTimersByTime(CHECK_DELAY_MS));
    expect(bodies).toEqual([{ definition, key: null }]);
  });

  it("asks a new concept for its key and checks nothing while the definition is empty", async () => {
    render();
    expect(host.querySelector("input[name=key]")!.hasAttribute("pattern")).toBe(true);
    expect(bodies).toEqual([]);
  });
});
