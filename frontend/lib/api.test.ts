import { afterEach, describe, expect, it, vi } from "vitest";
import { domainSchema, jsonRequest, MISSING_REASON_LABELS, missingReasonSchema, pageSchema, RequestError } from "./api";

afterEach(() => vi.unstubAllGlobals());

describe("built-in domains", () => {
  // The catalogue's `domains` is keyed by this enum and rejects unknown keys,
  // so every page fails if a backend domain (DomainKey) is missing here.
  it("match the backend's DomainKey, including life_events", () => {
    expect(domainSchema.options).toEqual([
      "education",
      "family",
      "work",
      "finances",
      "health",
      "housing",
      "life_events",
    ]);
  });
});

describe("missing reasons", () => {
  it("include no_relative, with a label", () => {
    expect(missingReasonSchema.parse("no_relative")).toBe("no_relative");
    expect(MISSING_REASON_LABELS.no_relative).toBe("no linked relative");
  });
});

describe("jsonRequest", () => {
  it("reads the message and issues of a 400, including a null concept", async () => {
    const body = {
      error: { status: 400, message: "Invalid filters." },
      issues: [
        { concept: "age", message: "The minimum is above the maximum." },
        { concept: null, message: "filter 'x': expected '<concept>:<condition>'" },
      ],
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => new Response(JSON.stringify(body), { status: 400 })),
    );
    const error = await jsonRequest("/api/").catch((caught: unknown) => caught);
    expect(error).toBeInstanceOf(RequestError);
    expect((error as RequestError).message).toBe("Invalid filters.");
    expect((error as RequestError).issues).toEqual(body.issues);
  });

  it("has no issues for an error without them", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(
        async () =>
          new Response(
            JSON.stringify({ error: { status: 404, message: "Not found." } }),
            { status: 404 },
          ),
      ),
    );
    const error = await jsonRequest("/api/").catch((caught: unknown) => caught);
    expect((error as RequestError).issues).toEqual([]);
  });
});

describe("page schema", () => {
  it("requires the predicate on the overview", () => {
    expect(
      pageSchema.safeParse({ page: "overview", meta: {}, data: {} }).error
        ?.message,
    ).toContain("predicate");
  });
});
